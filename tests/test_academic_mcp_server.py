"""Unit tests for the standalone SQLite FTS5 `scripts/academic_mcp_server.py`."""

import asyncio
import hashlib
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pytest
from mcp.types import CallToolResult

from scripts.academic_mcp_server import (
    CORPUS_SCHEMA_SQL,
    DEFAULT_CORPUS_RELATIVE_PATH,
    StandaloneCorpusDB,
    create_academic_mcp_server,
    parse_authors_field,
    resolve_db_path,
)


SQLITE_DELETE_HEADER_VERSIONS = b"\x01\x01"


@dataclass(slots=True, frozen=True, kw_only=True)
class SamplePaperSpec:
    """Seed record for constructing a `DELETE`-mode test SQLite corpus."""

    paper_id: str
    title: str
    authors: str
    section: str
    content: str


def _assert_delete_mode_unchanged(db_path: Path, expected_sha256: str) -> None:
    r"""Assert `DELETE` header bytes `b'\x01\x01'`, zero WAL/SHM files, and matching SHA-256."""
    assert not Path(f"{db_path}-wal").exists()
    assert not Path(f"{db_path}-shm").exists()
    raw = db_path.read_bytes()
    assert raw[18:20] == SQLITE_DELETE_HEADER_VERSIONS
    assert hashlib.sha256(raw).hexdigest() == expected_sha256


def _build_delete_mode_corpus(db_path: Path, spec: SamplePaperSpec) -> int:
    r"""Create a VACUUM-compacted `DELETE`-mode SQLite FTS5 corpus (`header[18:20] == b'\x01\x01'`).

    Args:
        db_path: Destination SQLite database file path.
        spec: Seed paper and chunk fields.

    Returns:
        Inserted `chunks.id` primary key.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode = DELETE;")
        conn.executescript(CORPUS_SCHEMA_SQL)
        with conn:
            conn.execute(
                """
                INSERT INTO papers (id, path, title, authors, is_parsed)
                VALUES (?, ?, ?, ?, 1);
                """,
                (
                    spec.paper_id,
                    f"papers/{spec.paper_id}.pdf",
                    spec.title,
                    spec.authors,
                ),
            )
            cur = conn.execute(
                """
                INSERT INTO chunks (paper_id, section_title, page_start, page_end, markdown_content, contains_math)
                VALUES (?, ?, 1, 3, ?, 1);
                """,
                (spec.paper_id, spec.section, spec.content),
            )
            chunk_id = int(cur.lastrowid or 1)
        conn.execute("VACUUM;")
    finally:
        conn.close()

    expected_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()
    _assert_delete_mode_unchanged(db_path, expected_sha)
    return chunk_id


def test_resolve_db_path_handles_placeholders_and_tilde(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fall back cleanly when `--db` or `ACADEMIC_CORPUS_DB_PATH` is unset or an unexpanded `${VAR}`."""
    monkeypatch.delenv("ACADEMIC_CORPUS_DB_PATH", raising=False)
    expected_default = (Path.home() / DEFAULT_CORPUS_RELATIVE_PATH).resolve()

    assert resolve_db_path(None) == expected_default
    assert resolve_db_path("") == expected_default
    assert resolve_db_path("${ACADEMIC_CORPUS_DB_PATH}") == expected_default
    assert resolve_db_path(":memory:") == Path(":memory:")

    explicit = tmp_path / "nested" / "corpus.db"
    assert resolve_db_path(explicit) == explicit.resolve()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            '["Crassidis, John L.", "Junkins, John L."]',
            ["Crassidis, John L.", "Junkins, John L."],
        ),
        (
            "Vallado, David A.; McClain, Wayne D.",
            ["Vallado, David A.", "McClain, Wayne D."],
        ),
        ("Bar-Shalom, Yaakov and Li, X. Rong", ["Bar-Shalom, Yaakov", "Li, X. Rong"]),
        ("   ", []),
    ],
)
def test_parse_authors_field(raw: str, expected: list[str]) -> None:
    """Split JSON arrays, commas, semicolons, and `'and'` author strings cleanly."""
    assert parse_authors_field(raw) == expected


def test_standalone_corpus_db_auto_initializes_and_searches(tmp_path: Path) -> None:
    """Auto-create parent directories, FTS5 triggers, BM25 search, chunk fetch, and author listing."""
    db_file = tmp_path / "fresh_dir" / "papers" / "academic_corpus.db"
    assert not db_file.exists()

    with StandaloneCorpusDB(db_file) as db:
        assert db_file.is_file()
        assert db.search_chunks("unscented kalman filter") == []
        assert db.search_chunks("   ") == []
        assert db.read_chunk(999) == {"error": "Chunk with ID 999 not found."}
        assert db.list_unique_authors() == []

        with db._conn:
            db._conn.execute(
                """
                INSERT INTO papers (id, path, title, authors, is_parsed)
                VALUES (?, ?, ?, ?, 1);
                """,
                (
                    "crassidis2003",
                    "papers/crassidis2003.pdf",
                    "Unscented Filtering for Spacecraft Attitude Estimation",
                    '["John L. Crassidis", "F. Landis Markley"]',
                ),
            )
            db._conn.execute(
                """
                INSERT INTO papers (id, path, title, authors, is_parsed)
                VALUES (?, ?, ?, ?, 1);
                """,
                (
                    "julier2004",
                    "papers/julier2004.pdf",
                    "Unscented Filtering and Nonlinear Estimation",
                    "Simon J. Julier and Jeffrey K. Uhlmann; F. Landis Markley",
                ),
            )
            cur = db._conn.execute(
                """
                INSERT INTO chunks (paper_id, section_title, page_start, page_end, markdown_content, contains_math)
                VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    "crassidis2003",
                    " Attitude Quaternion Kinematics ",
                    4,
                    6,
                    "Modified Rodrigues parameters avoid quaternion unit-norm singularities in unscented attitude filters.",
                    1,
                ),
            )
            chunk_id = int(cur.lastrowid or 1)

        hits = db.search_chunks("Rodrigues quaternion", limit=5)
        assert len(hits) == 1
        assert hits[0]["chunk_id"] == chunk_id
        assert hits[0]["paper_id"] == "crassidis2003"
        assert "Rodrigues" in hits[0]["snippet"]

        # Malformed FTS5 query syntax must fall back to quoted tokenization rather than raising
        fallback_hits = db.search_chunks('Rodrigues "quaternion AND (', limit=5)
        assert len(fallback_hits) == 1
        assert fallback_hits[0]["chunk_id"] == chunk_id

        chunk_data = db.read_chunk(chunk_id)
        assert (
            chunk_data["paper_title"]
            == "Unscented Filtering for Spacecraft Attitude Estimation"
        )
        assert chunk_data["contains_math"] is True
        assert "Modified Rodrigues parameters" in chunk_data["markdown_content"]

        assert db.list_unique_authors() == [
            "F. Landis Markley",
            "Jeffrey K. Uhlmann",
            "John L. Crassidis",
            "Simon J. Julier",
        ]


def test_create_academic_mcp_server_registers_expected_tools() -> None:
    """Expose `search_academic_corpus`, `read_parsed_chunk`, and `list_authors` on `MCPServer`."""
    app, db = create_academic_mcp_server(db_path=":memory:")
    try:
        assert app.name == "academic-corpus"
        assert db.read_only is True
        registered = {tool.name for tool in app._tool_manager.list_tools()}
        assert registered == {
            "search_academic_corpus",
            "read_parsed_chunk",
            "list_authors",
        }

        assert db.search_chunks("orbit") == []
    finally:
        db.close()


def test_existing_delete_mode_db_stays_byte_identical_and_read_only(
    tmp_path: Path,
) -> None:
    r"""Preserve `DELETE` header bytes `18..19 == b'\x01\x01'`, SHA-256, and zero WAL/SHM sidecars."""
    db_file = tmp_path / "dvc_cache" / "papers" / "academic_corpus.db"
    chunk_id = _build_delete_mode_corpus(
        db_file,
        SamplePaperSpec(
            paper_id="markley2003",
            title="Attitude Error Representations for Kalman Filtering",
            authors='["F. Landis Markley", "John L. Crassidis"]',
            section="Multiplicative Quaternion Error",
            content="Multiplicative attitude covariance lives on the three-dimensional tangent space.",
        ),
    )
    expected_sha256 = hashlib.sha256(db_file.read_bytes()).hexdigest()
    expected_stat = db_file.stat()

    # 1. Default StandaloneCorpusDB(existing_db) auto-detects read_only=True
    with StandaloneCorpusDB(db_file) as db:
        assert db.read_only is True
        assert db.file_signature == (
            expected_stat.st_ino,
            expected_stat.st_mtime_ns,
            expected_stat.st_size,
        )
        hits = db.search_chunks("tangent space")
        assert len(hits) == 1
        assert hits[0]["chunk_id"] == chunk_id
        assert hits[0]["paper_id"] == "markley2003"

        chunk = db.read_chunk(chunk_id)
        assert chunk["paper_id"] == "markley2003"
        assert "Multiplicative attitude covariance" in chunk["markdown_content"]
        assert db.list_unique_authors() == ["F. Landis Markley", "John L. Crassidis"]

        with pytest.raises(sqlite3.OperationalError):
            db._conn.execute(
                "INSERT INTO papers (id, path) VALUES ('illegal', 'papers/illegal.pdf');"
            )
        _assert_delete_mode_unchanged(db_file, expected_sha256)

    # 2. create_academic_mcp_server(existing_db) defaults to strict read_only=True
    app, mcp_db = create_academic_mcp_server(db_file)
    try:
        assert mcp_db.read_only is True
        search_res = asyncio.run(
            app.call_tool("search_academic_corpus", {"query": "tangent space"})
        )
        assert isinstance(search_res, CallToolResult)
        assert search_res.structured_content is not None
        search_payload = json.loads(str(search_res.structured_content["result"]))
        assert len(search_payload) == 1
        assert search_payload[0]["paper_id"] == "markley2003"

        chunk_res = asyncio.run(
            app.call_tool("read_parsed_chunk", {"chunk_id": chunk_id})
        )
        assert isinstance(chunk_res, CallToolResult)
        assert chunk_res.structured_content is not None
        chunk_payload = json.loads(str(chunk_res.structured_content["result"]))
        assert chunk_payload["paper_id"] == "markley2003"

        author_res = asyncio.run(app.call_tool("list_authors", {}))
        assert isinstance(author_res, CallToolResult)
        assert author_res.structured_content == {
            "result": ["F. Landis Markley", "John L. Crassidis"]
        }

        with pytest.raises(sqlite3.OperationalError):
            mcp_db._conn.execute("DELETE FROM papers;")
        _assert_delete_mode_unchanged(db_file, expected_sha256)
    finally:
        mcp_db.close()

    _assert_delete_mode_unchanged(db_file, expected_sha256)


def test_atomic_inode_replacement_auto_reconnects_across_all_queries(
    tmp_path: Path,
) -> None:
    """Auto-reconnect when `Path.replace` swaps `db_file` onto a new inode while open."""
    db_file = tmp_path / "papers" / "academic_corpus.db"
    v1_chunk_id = _build_delete_mode_corpus(
        db_file,
        SamplePaperSpec(
            paper_id="kalman1960",
            title="A New Approach to Linear Filtering and Prediction Problems",
            authors="Rudolf E. Kalman",
            section="Orthogonal Projections",
            content="Optimal linear filtering follows directly from orthogonal projection geometry.",
        ),
    )
    orig_ino = db_file.stat().st_ino

    # Keep three separate readers open to verify each query method triggers reconnection
    with (
        StandaloneCorpusDB(db_file) as db_search,
        StandaloneCorpusDB(db_file) as db_chunk,
        StandaloneCorpusDB(db_file) as db_authors,
    ):
        assert len(db_search.search_chunks("orthogonal projection")) == 1
        assert db_chunk.read_chunk(v1_chunk_id)["paper_id"] == "kalman1960"
        assert db_authors.list_unique_authors() == ["Rudolf E. Kalman"]

        staging_db = tmp_path / "papers" / "academic_corpus.db.rebuild"
        v2_chunk_id = _build_delete_mode_corpus(
            staging_db,
            SamplePaperSpec(
                paper_id="arasaratnam2009",
                title="Cubature Kalman Filters",
                authors='["Ienkaran Arasaratnam", "Simon Haykin"]',
                section="Spherical-Radial Cubature Rule",
                content="Third-degree spherical-radial cubature integrates Gaussian moments deterministically.",
            ),
        )
        new_ino = staging_db.stat().st_ino
        assert new_ino != orig_ino
        replaced_sha256 = hashlib.sha256(staging_db.read_bytes()).hexdigest()

        # Atomically replace db_file while all three connections still hold orig_ino open
        staging_db.replace(db_file)
        assert db_file.stat().st_ino == new_ino

        # 1. search_chunks auto-reconnects
        assert db_search.search_chunks("orthogonal projection") == []
        v2_hits = db_search.search_chunks("spherical radial cubature")
        assert len(v2_hits) == 1
        assert v2_hits[0]["paper_id"] == "arasaratnam2009"
        assert db_search.file_signature is not None
        assert db_search.file_signature[0] == new_ino

        # 2. read_chunk auto-reconnects independently
        v2_chunk = db_chunk.read_chunk(v2_chunk_id)
        assert v2_chunk["paper_id"] == "arasaratnam2009"
        assert "spherical-radial cubature" in v2_chunk["markdown_content"]
        assert db_chunk.file_signature is not None
        assert db_chunk.file_signature[0] == new_ino

        # 3. list_unique_authors auto-reconnects independently
        assert db_authors.list_unique_authors() == [
            "Ienkaran Arasaratnam",
            "Simon Haykin",
        ]
        assert db_authors.file_signature is not None
        assert db_authors.file_signature[0] == new_ino

        _assert_delete_mode_unchanged(db_file, replaced_sha256)

        # 4. Temporary unlink mid-rebuild drops the old fd and serves empty read-only fallback
        db_file.unlink()
        assert db_search.search_chunks("cubature") == []
        assert db_search.list_unique_authors() == []
        assert db_search.file_signature is None
        assert not db_file.exists()


def test_missing_db_path_starts_without_disk_writes_and_hot_connects(
    tmp_path: Path,
) -> None:
    """Create zero files/dirs when `db_path` is absent, then hot-connect `?mode=ro` when materialized."""
    missing_dir = tmp_path / "unpulled_dvc" / "data" / "papers"
    missing_file = missing_dir / "academic_corpus.db"
    assert not missing_dir.exists()

    _, db = create_academic_mcp_server(missing_file)
    try:
        assert db.read_only is True
        assert db.file_signature is None
        assert not missing_file.exists()
        assert not missing_dir.exists()

        assert db.search_chunks("factor graph") == []
        assert db.read_chunk(1) == {"error": "Chunk with ID 1 not found."}
        assert db.list_unique_authors() == []
        with pytest.raises(sqlite3.OperationalError):
            db._conn.execute("INSERT INTO papers (id, path) VALUES ('x', 'x.pdf');")

        assert not missing_file.exists()
        assert not missing_dir.exists()

        # Materialize a DELETE-mode corpus (simulating `dvc pull`)
        staging_db = tmp_path / "pulled_corpus.db"
        chunk_id = _build_delete_mode_corpus(
            staging_db,
            SamplePaperSpec(
                paper_id="dellaert2017",
                title="Factor Graphs for Robot Perception",
                authors="Frank Dellaert and Michael Kaess",
                section="MAP Smoothing on Manifolds",
                content="Sliding-window factor graphs solve maximum a posteriori estimation via nonlinear least squares.",
            ),
        )
        expected_sha256 = hashlib.sha256(staging_db.read_bytes()).hexdigest()
        missing_dir.mkdir(parents=True, exist_ok=True)
        staging_db.replace(missing_file)

        # Next query hot-connects ?mode=ro without touching header bytes or creating sidecars
        hits = db.search_chunks("maximum a posteriori")
        assert len(hits) == 1
        assert hits[0]["paper_id"] == "dellaert2017"
        assert db.read_chunk(chunk_id)["paper_id"] == "dellaert2017"
        assert db.list_unique_authors() == ["Frank Dellaert", "Michael Kaess"]
        assert db.file_signature is not None

        with pytest.raises(sqlite3.OperationalError):
            db._conn.execute("DELETE FROM chunks;")

        _assert_delete_mode_unchanged(missing_file, expected_sha256)
    finally:
        db.close()


def test_special_uri_characters_in_readonly_path_and_rw_inode_reconnect(
    tmp_path: Path,
) -> None:
    """Quote URI-special path characters (`#`, `?`, `%`, spaces) and reconnect RW mode on inode swap."""
    special_db = tmp_path / "dir with spaces #1" / "corpus?v1%20test.db"
    _build_delete_mode_corpus(
        special_db,
        SamplePaperSpec(
            paper_id="shuster1993",
            title="A Survey of Attitude Representations",
            authors="Malcolm D. Shuster",
            section="Quaternion Algebra",
            content="Scalar-last JPL quaternion multiplication convention.",
        ),
    )
    expected_sha256 = hashlib.sha256(special_db.read_bytes()).hexdigest()

    with StandaloneCorpusDB(special_db, read_only=True) as ro_db:
        assert len(ro_db.search_chunks("Shuster OR quaternion")) == 1
        assert ro_db.list_unique_authors() == ["Malcolm D. Shuster"]
        _assert_delete_mode_unchanged(special_db, expected_sha256)

    # Explicit read_only=False also reconnects if file is replaced on a new inode
    rw_db_file = tmp_path / "rw" / "corpus.db"
    with StandaloneCorpusDB(rw_db_file, read_only=False) as rw_db:
        assert rw_db.read_only is False
        assert rw_db.list_unique_authors() == []
        replacement_rw = tmp_path / "rw" / "corpus_next.db"
        _build_delete_mode_corpus(
            replacement_rw,
            SamplePaperSpec(
                paper_id="barfoot2024",
                title="State Estimation for Robotics",
                authors="Timothy D. Barfoot",
                section="Matrix Lie Groups",
                content="Baker-Campbell-Hausdorff Jacobian approximations on SO(3).",
            ),
        )
        replacement_rw.replace(rw_db_file)
        assert rw_db.list_unique_authors() == ["Timothy D. Barfoot"]
