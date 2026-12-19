#!/usr/bin/env python3
"""Standalone Academic Corpus Model Context Protocol (MCP) Server.

Provides a zero-repo-dependency stdio MCP server exposing full-text search
(`search_academic_corpus`), chunk retrieval (`read_parsed_chunk`), and author
enumeration (`list_authors`) over a local SQLite FTS5 academic corpus database.

Schema-compatible with `heimdall-astro`'s `academic_corpus.db` while running
cleanly on any Ubuntu Linux or macOS machine without requiring a repository
checkout. Existing on-disk databases open strictly read-only (`?mode=ro`) to
preserve `DELETE` journal headers without `-wal`/`-shm` sidecars, missing paths
serve an empty in-memory read-only FTS5 schema without touching disk, and open
connections automatically hot-reconnect across atomic inode/mtime updates.
"""

import argparse
import contextlib
import json
import logging
import os
import re
import sqlite3
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self

from mcp.server.mcpserver import MCPServer


if TYPE_CHECKING:
    from types import TracebackType


logger = logging.getLogger("academic_mcp")

DEFAULT_CORPUS_RELATIVE_PATH = (
    Path(".local") / "share" / "mimir-agent-kit" / "academic_corpus.db"
)
_UNEXPANDED_PLACEHOLDER_RE = re.compile(r"^\$\{[A-Za-z0-9_]+\}$")
_SQLITE_HEADER_MAGIC = b"SQLite format 3\x00"
_SQLITE_DELETE_VERSIONS = b"\x01\x01"
_SQLITE_HEADER_PREFIX_BYTES = 20

CORPUS_SCHEMA_SQL: str = """
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    size_bytes INTEGER,
    sha256 TEXT,
    acquisition_source TEXT,
    title TEXT,
    authors TEXT,
    abstract TEXT,
    tldr TEXT,
    parsed_dir TEXT,
    is_parsed BOOLEAN DEFAULT 0
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    paper_id TEXT,
    section_title TEXT,
    page_start INTEGER,
    page_end INTEGER,
    markdown_content TEXT,
    contains_math BOOLEAN DEFAULT 0,
    FOREIGN KEY (paper_id) REFERENCES papers (id)
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    paper_id UNINDEXED,
    section_title,
    markdown_content,
    content='chunks',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, paper_id, section_title, markdown_content)
    VALUES (new.id, new.paper_id, new.section_title, new.markdown_content);
END;

CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, paper_id, section_title, markdown_content)
    VALUES ('delete', old.id, old.paper_id, old.section_title, old.markdown_content);
END;

CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, paper_id, section_title, markdown_content)
    VALUES ('delete', old.id, old.paper_id, old.section_title, old.markdown_content);
    INSERT INTO chunks_fts(rowid, paper_id, section_title, markdown_content)
    VALUES (new.id, new.paper_id, new.section_title, new.markdown_content);
END;

CREATE INDEX IF NOT EXISTS idx_papers_is_parsed ON papers(is_parsed);
CREATE INDEX IF NOT EXISTS idx_chunks_paper_id ON chunks(paper_id);
"""
_SCHEMA_SQL: str = CORPUS_SCHEMA_SQL

_JOINED_FTS_SEARCH_SQL: str = """
SELECT
    c.id AS chunk_id,
    c.paper_id,
    c.section_title,
    c.page_start,
    c.page_end,
    p.title AS paper_title,
    p.authors,
    snippet(chunks_fts, -1, '<b>', '</b>', '...', 25) AS snippet,
    chunks_fts.rank
FROM chunks_fts
JOIN chunks c ON c.id = chunks_fts.rowid
JOIN papers p ON p.id = c.paper_id
WHERE chunks_fts MATCH ?
ORDER BY chunks_fts.rank ASC
LIMIT ?;
"""

_READ_CHUNK_SQL: str = """
SELECT
    c.id AS chunk_id,
    c.paper_id,
    c.section_title,
    c.page_start,
    c.page_end,
    c.markdown_content,
    c.contains_math,
    p.title AS paper_title,
    p.authors
FROM chunks c
JOIN papers p ON p.id = c.paper_id
WHERE c.id = ?;
"""

_LIST_AUTHORS_SQL: str = """
SELECT DISTINCT authors
FROM papers
WHERE authors IS NOT NULL AND trim(authors) != '';
"""


def resolve_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve the target SQLite corpus path, expanding `~` and handling placeholders.

    Falls back to `~/.local/share/mimir-agent-kit/academic_corpus.db` when `db_path`
    (and `ACADEMIC_CORPUS_DB_PATH`) is unset, empty, or an unexpanded `${VAR}`
    plugin variable placeholder.

    Args:
        db_path: Explicit path string/object, `':memory:'`, or `None`.

    Returns:
        Resolved `Path` to the SQLite database (or `Path(':memory:')`).
    """
    candidate = (
        str(db_path).strip()
        if db_path is not None
        else os.environ.get("ACADEMIC_CORPUS_DB_PATH", "").strip()
    )
    if not candidate or _UNEXPANDED_PLACEHOLDER_RE.match(candidate):
        return (Path.home() / DEFAULT_CORPUS_RELATIVE_PATH).resolve()
    if candidate == ":memory:":
        return Path(":memory:")
    return Path(candidate).expanduser().resolve()


def parse_authors_field(raw_text: str) -> list[str]:
    """Parse and normalize author names from a database `authors` column value.

    Handles JSON arrays (e.g., `'["Author A", "Author B"]'`), semicolon/BibTeX
    `'Last, First'` lists, and comma- or `'and'`-delimited `'First Last'` lists.

    Args:
        raw_text: Raw string value from `papers.authors`.

    Returns:
        List of stripped, non-empty author names.
    """
    cleaned = raw_text.strip()
    if not cleaned:
        return []

    if cleaned.startswith("[") and cleaned.endswith("]"):
        with contextlib.suppress(json.JSONDecodeError, ValueError):
            parsed = json.loads(cleaned)
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]

    if ";" in cleaned:
        parts = re.split(r";|\band\b", cleaned)
    elif (
        re.search(r"\band\b", cleaned)
        and cleaned.count(",") == len(re.findall(r"\band\b", cleaned)) + 1
    ):
        parts = re.split(r"\band\b", cleaned)
    else:
        parts = re.split(r"[,;]|\band\b", cleaned)
    return [part.strip() for part in parts if part.strip()]


class StandaloneCorpusDB:
    """Thread-safe SQLite FTS5 wrapper for the academic paper corpus."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        *,
        read_only: bool | None = None,
    ) -> None:
        """Open (and initialize if writable) the SQLite academic corpus database.

        When `read_only` is `None`, existing on-disk database files open strictly
        read-only (`?mode=ro`) to preserve `DELETE` journal headers without creating
        `-wal`/`-shm` sidecars, whereas `:memory:` and non-existent paths open in
        auto-initializing read-write mode for standalone callers.

        Args:
            db_path: Path to SQLite database file, `':memory:'`, or `None` for default.
            read_only: Explicit read-only toggle, or `None` to auto-detect from disk.
        """
        resolved = resolve_db_path(db_path)
        self.is_memory: bool = str(resolved) == ":memory:"
        self.db_path: Path = resolved
        self.raw_path: str = ":memory:" if self.is_memory else str(resolved)
        self._lock = threading.RLock()
        self._closed: bool = False

        initial_sig = self._stat_signature()
        self.read_only: bool = (
            (initial_sig is not None) if read_only is None else read_only
        )
        self._file_sig: tuple[int, int, int] | None = None
        self._conn: sqlite3.Connection = self._create_connection(initial_sig)

    @property
    def file_signature(self) -> tuple[int, int, int] | None:
        """Active `(st_ino, st_mtime_ns, st_size)` disk signature, if any."""
        with self._lock:
            return self._file_sig

    def _stat_signature(self) -> tuple[int, int, int] | None:
        """Return `(st_ino, st_mtime_ns, st_size)` for on-disk `db_path`, or `None`.

        Returns:
            Stat signature tuple when `db_path` exists on disk, otherwise `None`.
        """
        if self.is_memory:
            return None
        try:
            st = self.db_path.stat()
        except OSError:
            return None
        return (st.st_ino, st.st_mtime_ns, st.st_size)

    def _open_readonly_memory_fallback(self) -> sqlite3.Connection:
        """Create an in-memory FTS5 connection locked with `PRAGMA query_only = ON`.

        Returns:
            Initialized read-only `:memory:` SQLite connection.
        """
        conn = sqlite3.connect(
            ":memory:",
            timeout=5.0,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.executescript(_SCHEMA_SQL)
        conn.execute("PRAGMA query_only = ON;")
        self._file_sig = None
        return conn

    def _create_connection(
        self,
        sig: tuple[int, int, int] | None,
    ) -> sqlite3.Connection:
        """Open and configure a SQLite connection matching `read_only` and disk state.

        Args:
            sig: Pre-fetched `(st_ino, st_mtime_ns, st_size)` signature, or `None`.

        Returns:
            Configured `sqlite3.Connection` instance.

        Raises:
            sqlite3.OperationalError: If an existing on-disk database cannot be opened.
        """
        if self.read_only:
            if self.is_memory or sig is None:
                return self._open_readonly_memory_fallback()

            quoted_path = urllib.parse.quote(self.db_path.as_posix(), safe="/:")
            ro_uri = f"file:{quoted_path}?mode=ro"
            try:
                conn = sqlite3.connect(
                    ro_uri,
                    timeout=5.0,
                    check_same_thread=False,
                    uri=True,
                )
            except sqlite3.OperationalError:
                if not self.db_path.exists():
                    return self._open_readonly_memory_fallback()
                raise

            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout = 5000;")
            conn.execute("PRAGMA query_only = ON;")
            self._file_sig = self._stat_signature() or sig
            return conn

        if not self.is_memory:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        conn = sqlite3.connect(
            self.raw_path,
            timeout=5.0,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        if not self.is_memory:
            conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(_SCHEMA_SQL)
        self._file_sig = self._stat_signature()
        return conn

    def _cleanup_orphaned_wal_on_rw_inode_swap(self) -> None:
        """Remove orphaned `-wal`/`-shm` sidecars when RW mode swaps onto a `DELETE` DB."""
        try:
            with self.db_path.open("rb") as fh:
                header = fh.read(_SQLITE_HEADER_PREFIX_BYTES)
        except OSError:
            return
        if (
            len(header) == _SQLITE_HEADER_PREFIX_BYTES
            and header[:16] == _SQLITE_HEADER_MAGIC
            and header[18:20] == _SQLITE_DELETE_VERSIONS
        ):
            for suffix in ("-wal", "-shm"):
                with contextlib.suppress(OSError):
                    Path(f"{self.db_path}{suffix}").unlink(missing_ok=True)

    def _ensure_fresh_connection(self) -> None:
        """Reconnect when the on-disk SQLite file is created, modified, or replaced."""
        with self._lock:
            if self.is_memory or self._closed:
                return
            current_sig = self._stat_signature()
            if self.read_only:
                needs_reconnect = current_sig != self._file_sig
            else:
                needs_reconnect = (
                    current_sig is not None
                    and self._file_sig is not None
                    and current_sig[0] != self._file_sig[0]
                )
            if not needs_reconnect:
                return

            previous_sig = self._file_sig
            with contextlib.suppress(sqlite3.Error):
                self._conn.close()
            if not self.read_only and current_sig is not None:
                self._cleanup_orphaned_wal_on_rw_inode_swap()
                current_sig = self._stat_signature()
            self._conn = self._create_connection(current_sig)
            logger.info(
                "Reconnected academic corpus DB (path=%s, read_only=%s, prev_sig=%s, new_sig=%s)",
                self.db_path,
                self.read_only,
                previous_sig,
                self._file_sig,
            )

    def search_chunks(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        """Search indexed chunks via FTS5 BM25 ranking with syntax-error fallback.

        Args:
            query: Keyword search expression or phrase.
            limit: Maximum number of results to return.

        Returns:
            List of matched chunk metadata dictionaries ordered by BM25 rank.
        """
        trimmed = query.strip()
        if not trimmed or limit <= 0:
            return []

        with self._lock:
            self._ensure_fresh_connection()
            try:
                cursor = self._conn.execute(_JOINED_FTS_SEARCH_SQL, (trimmed, limit))
                rows = cursor.fetchall()
            except sqlite3.OperationalError:
                fts_operators = {"AND", "OR", "NOT", "NEAR"}
                tokens = [
                    tok
                    for tok in re.findall(r'"[^"]*"|\b\w+\b', trimmed)
                    if tok not in fts_operators
                ]
                if not tokens:
                    return []
                safe_tokens = [
                    tok if (tok.startswith('"') and tok.endswith('"')) else f'"{tok}"'
                    for tok in tokens
                ]
                safe_query = " ".join(safe_tokens)
                try:
                    cursor = self._conn.execute(
                        _JOINED_FTS_SEARCH_SQL, (safe_query, limit)
                    )
                    rows = cursor.fetchall()
                except sqlite3.OperationalError:
                    return []

        return [
            {
                "chunk_id": int(row["chunk_id"])
                if row["chunk_id"] is not None
                else None,
                "paper_id": str(row["paper_id"]),
                "paper_title": str(row["paper_title"])
                if row["paper_title"] is not None
                else None,
                "authors": str(row["authors"]) if row["authors"] is not None else None,
                "section_title": str(row["section_title"])
                if row["section_title"] is not None
                else None,
                "page_start": int(row["page_start"])
                if row["page_start"] is not None
                else None,
                "page_end": int(row["page_end"])
                if row["page_end"] is not None
                else None,
                "snippet": str(row["snippet"]),
                "rank": float(row["rank"]),
            }
            for row in rows
        ]

    def read_chunk(self, chunk_id: int) -> dict[str, Any]:
        """Fetch full Markdown content and paper metadata for a single chunk ID.

        Args:
            chunk_id: Integer primary key in `chunks.id`.

        Returns:
            Chunk dictionary, or `{'error': ...}` if `chunk_id` does not exist.
        """
        with self._lock:
            self._ensure_fresh_connection()
            cursor = self._conn.execute(_READ_CHUNK_SQL, (chunk_id,))
            row = cursor.fetchone()

        if row is None:
            return {"error": f"Chunk with ID {chunk_id} not found."}

        return {
            "chunk_id": int(row["chunk_id"]),
            "paper_id": str(row["paper_id"]),
            "paper_title": str(row["paper_title"])
            if row["paper_title"] is not None
            else None,
            "authors": str(row["authors"]) if row["authors"] is not None else None,
            "section_title": str(row["section_title"])
            if row["section_title"] is not None
            else None,
            "page_start": int(row["page_start"])
            if row["page_start"] is not None
            else None,
            "page_end": int(row["page_end"]) if row["page_end"] is not None else None,
            "contains_math": bool(row["contains_math"]),
            "markdown_content": str(row["markdown_content"]),
        }

    def list_unique_authors(self) -> list[str]:
        """Return a case-insensitively sorted list of unique authors in the corpus.

        Returns:
            Sorted list of deduplicated author names.
        """
        with self._lock:
            self._ensure_fresh_connection()
            cursor = self._conn.execute(_LIST_AUTHORS_SQL)
            raw_rows = cursor.fetchall()

        authors_set: set[str] = set()
        for (raw_entry,) in raw_rows:
            if raw_entry:
                authors_set.update(parse_authors_field(str(raw_entry)))

        return sorted(authors_set, key=str.casefold)

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self._closed = True
            self._conn.close()

    def __enter__(self) -> Self:
        """Enter context manager.

        Returns:
            Active `StandaloneCorpusDB` instance.
        """
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Close the SQLite connection on context exit."""
        self.close()


def create_academic_mcp_server(
    db_path: Path | str | None = None,
    server_name: str = "academic-corpus",
    *,
    read_only: bool = True,
) -> tuple[MCPServer, StandaloneCorpusDB]:
    """Create and configure the Academic Corpus `MCPServer` and backing database.

    Args:
        db_path: Optional path to SQLite database (or `':memory:'` for tests).
        server_name: Identifier for the MCP server instance.
        read_only: Open corpus in strict read-only mode (`?mode=ro` / `query_only`).

    Returns:
        Tuple of `(MCPServer, StandaloneCorpusDB)`.
    """
    db = StandaloneCorpusDB(db_path, read_only=read_only)

    app = MCPServer(
        name=server_name,
        version="1.0.0",
        instructions=(
            "Provides full-text FTS5 BM25 search, chunk Markdown retrieval, and author lookup over locally indexed academic and engineering papers."
        ),
    )

    @app.tool()
    def search_academic_corpus(query: str, limit: int = 10) -> str:
        """Search academic paper chunks using FTS5 full-text search with BM25 ranking.

        Args:
            query: Keyword search expression or phrase.
            limit: Maximum number of search results to return (default 10).

        Returns:
            Formatted JSON string containing matched chunk metadata and snippets.
        """
        return json.dumps(db.search_chunks(query=query, limit=limit), indent=2)

    @app.tool()
    def read_parsed_chunk(chunk_id: int) -> str:
        """Retrieve complete parsed Markdown content and metadata for a specific chunk.

        Args:
            chunk_id: Database integer primary key of the target chunk.

        Returns:
            JSON string containing chunk metadata and Markdown content, or an error object.
        """
        return json.dumps(db.read_chunk(chunk_id=chunk_id), indent=2)

    @app.tool()
    def list_authors() -> list[str]:
        """List all unique authors across registered papers in the academic corpus.

        Returns:
            Alphabetically sorted list of deduplicated author names.
        """
        return db.list_unique_authors()

    return (app, db)


def main(argv: list[str] | None = None) -> None:
    """Run the Academic Corpus MCP server over standard I/O (`stdio`).

    All diagnostics are routed strictly to `sys.stderr` to preserve JSON-RPC frames
    on `sys.stdout`.

    Args:
        argv: Optional CLI argument list (defaults to `sys.argv[1:]`).
    """
    parser = argparse.ArgumentParser(
        prog="academic_mcp_server",
        description="Standalone Read-Only Academic Corpus MCP Server (SQLite FTS5)",
    )
    parser.add_argument(
        "--db",
        type=str,
        default=None,
        help="Path to SQLite academic corpus database (falls back to ACADEMIC_CORPUS_DB_PATH or ~/.local/share/mimir-agent-kit/academic_corpus.db)",
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Diagnostic logging level (routed strictly to stderr)",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, str(args.log_level).upper()),
        stream=sys.stderr,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    app, db = create_academic_mcp_server(db_path=args.db, read_only=True)
    logger.info(
        "Starting Academic Corpus MCP Server (db_path=%s, read_only=%s, on_disk=%s)",
        db.db_path,
        db.read_only,
        db.file_signature is not None,
    )
    try:
        app.run(transport="stdio")
    finally:
        db.close()


if __name__ == "__main__":
    main()
