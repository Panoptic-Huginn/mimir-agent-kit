"""Unit and integration tests for ``scripts.pdf_notebook_splitter``."""

import hashlib
import itertools
import json
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pypdf
import pytest
import yaml
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    Destination,
    DictionaryObject,
    Fit,
    NameObject,
    TextStringObject,
)

from scripts.pdf_notebook_splitter import (
    GEMINI_NOTEBOOK_HARD_MAX_BYTES,
    GEMINI_NOTEBOOK_HARD_MAX_WORDS,
    NotebookBudget,
    SectionSelector,
    SliceBundleSpec,
    build_bundle,
    collect_bookmarks,
    filter_bookmarks,
    load_bundle_specs,
    main,
    normalize_bookmark_title,
    resolve_selector,
    run_batch,
    split_pdf_for_notebook,
)


if TYPE_CHECKING:
    from collections.abc import Sequence


def _append_text_page(writer: PdfWriter, lines: Sequence[str]) -> None:
    """Append a synthetic PDF page containing extractable Helvetica text.

    Args:
        writer: Target ``PdfWriter`` receiving the new page.
        lines: Text lines rendered into the page content stream.
    """
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})
    })

    ops = ["BT", "/F1 10 Tf", "72 720 Td"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx > 0:
            ops.append("0 -12 Td")
        ops.append(f"({escaped}) Tj")
    ops.append("ET")

    stream = DecodedStreamObject()
    stream.set_data("\n".join(ops).encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)


def _make_words(prefix: str, count: int) -> list[str]:
    """Generate deterministic wrapped lines totaling ``count`` whitespace tokens.

    Args:
        prefix: Token prefix identifying the originating page.
        count: Exact number of words to emit across lines.

    Returns:
        List of text lines with up to 10 words per line.
    """
    tokens = [f"{prefix}_w{i}" for i in range(count)]
    return [" ".join(tokens[i : i + 10]) for i in range(0, len(tokens), 10)]


def _make_dense_lines(page_idx: int, line_count: int) -> list[str]:
    """Generate deterministic pseudo-random hex lines to stress PDF byte size.

    Args:
        page_idx: Zero-based page index used to salt SHA-256 hashes.
        line_count: Number of 64-char hex lines to generate.

    Returns:
        List of pseudo-random ASCII hex strings.
    """
    return [
        hashlib.sha256(f"page-{page_idx}-row-{row}".encode()).hexdigest()
        for row in range(line_count)
    ]


def _build_structured_pdf(
    out_path: Path,
    *,
    front_matter_pages: int = 1,
    trailing_pages: int = 1,
    words_per_page: int = 40,
) -> Path:
    """Create a multi-chapter synthetic PDF with nested outlines and exact words.

    Args:
        out_path: Destination PDF path.
        front_matter_pages: Unbookmarked pages before Chapter 1.
        trailing_pages: Unbookmarked pages after the last chapter.
        words_per_page: Word count per page.

    Returns:
        Path to the created PDF file.
    """
    writer = PdfWriter()
    for p in range(front_matter_pages):
        _append_text_page(writer, _make_words(f"front{p}", words_per_page))

    # Chapter 1 (4 pages, 2 subsections)
    ch1_start = len(writer.pages)
    for p in range(4):
        _append_text_page(writer, _make_words(f"ch1p{p}", words_per_page))
    ch1_ref = writer.add_outline_item(
        title="1 Chapter\u2019s Overview", page_number=ch1_start, parent=None
    )
    writer.add_outline_item(
        title="1.1 First Subsection", page_number=ch1_start, parent=ch1_ref
    )
    writer.add_outline_item(
        title="1.2 Second Subsection", page_number=ch1_start + 2, parent=ch1_ref
    )

    # Chapter 2 (4 pages, 2 subsections)
    ch2_start = len(writer.pages)
    for p in range(4):
        _append_text_page(writer, _make_words(f"ch2p{p}", words_per_page))
    ch2_ref = writer.add_outline_item(
        title="2 Virtualization & MMU", page_number=ch2_start, parent=None
    )
    writer.add_outline_item(
        title="2.1 Stage-2 Walks", page_number=ch2_start, parent=ch2_ref
    )
    writer.add_outline_item(
        title="2.2 SMMUv3 Tables", page_number=ch2_start + 2, parent=ch2_ref
    )

    # Chapter 3 (3 pages, no child bookmarks)
    ch3_start = len(writer.pages)
    for p in range(3):
        _append_text_page(writer, _make_words(f"ch3p{p}", words_per_page))
    writer.add_outline_item(title="3 Appendix K11", page_number=ch3_start, parent=None)

    for p in range(trailing_pages):
        _append_text_page(writer, _make_words(f"trail{p}", words_per_page))

    with out_path.open("wb") as handle:
        writer.write(handle)
    return out_path


def _collect_outline_titles_and_pages(reader: PdfReader) -> list[tuple[str, int]]:
    """Flatten outline titles and resolved 0-based page numbers for assertions.

    Args:
        reader: Open ``PdfReader`` to inspect.

    Returns:
        List of ``(title, page_index)`` pairs across the full outline tree.
    """
    items: list[tuple[str, int]] = []

    def walk(nodes: Sequence[object]) -> None:
        for node in nodes:
            if isinstance(node, list):
                walk(cast("list[object]", node))
            elif isinstance(node, Destination):
                page_num = reader.get_destination_page_number(node)
                assert page_num is not None
                items.append((node.title or "", page_num))

    walk(reader.outline)
    return items


@pytest.mark.unit
def test_normalize_bookmark_title() -> None:
    """Verify typographic quote, dash, and whitespace normalization."""
    raw = "  12.1  About\u2019s \u201cModel\u201d \u2014  Rev\t1  "
    assert normalize_bookmark_title(raw) == '12.1 About\'s "Model" - Rev 1'


@pytest.mark.unit
def test_collect_filter_and_resolve_bookmarks(tmp_path: Path) -> None:
    """Verify O(N) outline indexing, depth/text filters, and selector validation."""
    pdf_path = _build_structured_pdf(tmp_path / "manual.pdf")
    reader = PdfReader(str(pdf_path))
    entries = collect_bookmarks(reader)

    assert len(entries) == 7
    top_only = filter_bookmarks(entries, max_depth=0)
    assert [e.title for e in top_only] == [
        "1 Chapter\u2019s Overview",
        "2 Virtualization & MMU",
        "3 Appendix K11",
    ]
    assert top_only[0].start_page == 1
    assert top_only[0].end_page_exclusive == 5

    smmu = filter_bookmarks(entries, text_filter="smmuv3")
    assert len(smmu) == 1
    assert smmu[0].start_page == 7

    # Curly apostrophe matches plain ASCII selector.
    ch1 = resolve_selector(
        entries, SectionSelector(kind="prefix", pattern="1 Chapter's")
    )
    assert ch1.start_page == 1
    assert ch1.end_page_exclusive == 5

    k11 = resolve_selector(entries, SectionSelector(kind="regex", pattern=r"K11$"))
    assert k11.start_page == 9
    assert k11.end_page_exclusive == 13

    with pytest.raises(ValueError, match="matched 0 bookmarks"):
        resolve_selector(entries, SectionSelector(kind="prefix", pattern="Missing"))

    with pytest.raises(ValueError, match="matched 2 bookmarks"):
        resolve_selector(entries, SectionSelector(kind="regex", pattern=r"Subsection$"))


@pytest.mark.unit
def test_notebook_budget_validation() -> None:
    """Verify NotebookBudget rejects non-positive or over-ceiling limits."""
    default_budget = NotebookBudget()
    assert default_budget.max_words < GEMINI_NOTEBOOK_HARD_MAX_WORDS
    assert default_budget.max_bytes < GEMINI_NOTEBOOK_HARD_MAX_BYTES

    with pytest.raises(ValueError, match="max_words"):
        NotebookBudget(max_words=GEMINI_NOTEBOOK_HARD_MAX_WORDS + 1)

    with pytest.raises(ValueError, match="max_words"):
        NotebookBudget(max_words=0)

    with pytest.raises(ValueError, match="max_bytes"):
        NotebookBudget(max_bytes=GEMINI_NOTEBOOK_HARD_MAX_BYTES + 1)

    with pytest.raises(ValueError, match="max_pages"):
        NotebookBudget(max_pages=0)


@pytest.mark.unit
def test_build_bundle_and_batch_mode(tmp_path: Path) -> None:
    """Verify named slicing, outline remapping, batch execution, and invalid specs."""
    raw_dir = tmp_path / "raw"
    out_dir = tmp_path / "sliced"
    raw_dir.mkdir()
    _build_structured_pdf(raw_dir / "manual.pdf")

    spec_path = tmp_path / "spec.json"
    spec_path.write_text(
        json.dumps({
            "bundles": [
                {
                    "output_name": "ch1_and_3.pdf",
                    "source_pdf": "manual.pdf",
                    "dr_module": "DR-04",
                    "title": "Chapters 1 and 3",
                    "description": "Selected chapters for verification.",
                    "selectors": [
                        {"kind": "prefix", "pattern": "1 Chapter's"},
                        {"kind": "prefix", "pattern": "3 Appendix K11"},
                    ],
                }
            ]
        }),
        encoding="utf-8",
    )

    specs = load_bundle_specs(spec_path)
    results, counts = run_batch(specs, raw_dir, out_dir)
    assert counts == {"manual.pdf": 13}
    assert len(results) == 1
    res = results[0]
    assert res.output_pages == 8  # 4 pp from Ch1 + 4 pp from Ch3+trailing
    assert len(res.sha256) == 64

    out_reader = PdfReader(str(out_dir / "ch1_and_3.pdf"))
    assert len(out_reader.pages) == 8
    bookmarks = _collect_outline_titles_and_pages(out_reader)
    assert bookmarks == [
        ("1 Chapter\u2019s Overview", 0),
        ("1.1 First Subsection", 0),
        ("1.2 Second Subsection", 2),
        ("3 Appendix K11", 4),
    ]

    # Validate build_bundle directly with keep_annots=True as well.
    direct_out = tmp_path / "direct.pdf"
    src_reader = PdfReader(str(raw_dir / "manual.pdf"))
    direct_res = build_bundle(
        reader=src_reader,
        entries=collect_bookmarks(src_reader),
        spec=SliceBundleSpec(
            output_name="direct.pdf",
            source_pdf="manual.pdf",
            dr_module="CUSTOM",
            title="Direct",
            description="Direct slice",
            selectors=(SectionSelector(kind="prefix", pattern="2 Virtualization"),),
        ),
        out_path=direct_out,
        keep_annots=True,
    )
    assert direct_res.output_pages == 4

    bad_cfg = tmp_path / "bad.json"
    bad_cfg.write_text('{"bundles": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="non-empty JSON array"):
        load_bundle_specs(bad_cfg)


@pytest.mark.integration
def test_split_for_notebook_bookmark_subdivision_and_full_coverage(
    tmp_path: Path,
) -> None:
    """Verify bookmark-aware splitting, leaf fallback, and 100% page coverage."""
    pdf_path = _build_structured_pdf(
        tmp_path / "arm_trm.pdf",
        front_matter_pages=1,
        trailing_pages=1,
        words_per_page=40,
    )
    # 13 total pages * 40 words = 520 words.
    # Ch1 = 160 words (2 subsections * 80 words), Ch2 = 160 words, Ch3+trail = 160 words.
    # With max_words=100, Ch1 and Ch2 subdivide at subsections (80w each),
    # while Ch3+trail (4 pp, 160w, no child bookmarks) splits by leaf pages (80w+80w)!
    out_dir = tmp_path / "parts"
    parts = split_pdf_for_notebook(
        pdf_path=pdf_path,
        out_dir=out_dir,
        budget=NotebookBudget(max_words=100, max_bytes=1_000_000, max_pages=10),
    )

    assert len(parts) >= 5
    # Exact contiguous page coverage with zero gaps or duplicates.
    assert parts[0].source_start_page == 1
    assert parts[-1].source_end_page == 13
    for prev, curr in itertools.pairwise(parts):
        assert curr.source_start_page == prev.source_end_page + 1

    for part in parts:
        assert part.word_count <= 100
        assert part.size_bytes <= 1_000_000
        assert part.has_extractable_text is True
        part_reader = PdfReader(str(out_dir / part.output_name))
        assert len(part_reader.pages) == part.page_count
        # Every outline destination in the part resolves cleanly inside [0, page_count).
        for _, pg in _collect_outline_titles_and_pages(part_reader):
            assert 0 <= pg < part.page_count


@pytest.mark.integration
def test_split_for_notebook_byte_bisection_and_sampled_mode(tmp_path: Path) -> None:
    """Verify automatic post-write byte bisection and sampled word counting."""
    writer = PdfWriter()
    for p in range(6):
        _append_text_page(writer, _make_dense_lines(p, line_count=45))
    writer.add_outline_item(title="Dense Chapter", page_number=0, parent=None)
    writer.add_outline_item(title="Second Half", page_number=3, parent=None)

    dense_pdf = tmp_path / "dense_manual.pdf"
    with dense_pdf.open("wb") as handle:
        writer.write(handle)
    whole_size = dense_pdf.stat().st_size

    # Pick a byte cap smaller than the whole PDF (~half) while words/pages allow all 6 pp,
    # forcing _emit_part_with_bisection to bisect until every file fits max_bytes.
    tight_cap = max(5_000, (whole_size // 2) + 1_200)
    out_dir = tmp_path / "bisected"
    parts = split_pdf_for_notebook(
        pdf_path=dense_pdf,
        out_dir=out_dir,
        budget=NotebookBudget(
            max_words=50_000,
            max_bytes=tight_cap,
            max_pages=None,
            word_count_mode="sampled",
        ),
    )

    assert len(parts) >= 2
    assert sum(p.page_count for p in parts) == 6
    assert parts[0].source_start_page == 1
    assert parts[-1].source_end_page == 6
    for part in parts:
        actual = (out_dir / part.output_name).stat().st_size
        assert actual == part.size_bytes
        assert actual <= tight_cap

    # Single-page oversized PDF must raise ValueError cleanly without leftover temps.
    single_writer = PdfWriter()
    _append_text_page(single_writer, _make_dense_lines(99, line_count=80))
    one_page_pdf = tmp_path / "one_huge_page.pdf"
    with one_page_pdf.open("wb") as handle:
        single_writer.write(handle)

    fail_dir = tmp_path / "fail_bisect"
    with pytest.raises(ValueError, match="exceeds max_bytes"):
        split_pdf_for_notebook(
            pdf_path=one_page_pdf,
            out_dir=fail_dir,
            budget=NotebookBudget(max_words=50_000, max_bytes=1_000, max_pages=None),
        )
    assert list(fail_dir.glob("*.pdf")) == []


@pytest.mark.unit
def test_split_for_notebook_rejects_encrypted_and_warns_blank_text(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify encrypted PDFs fail fast and textless PDFs warn cleanly."""
    enc_writer = PdfWriter()
    _append_text_page(enc_writer, ["secret"])
    enc_writer.encrypt("password")
    enc_pdf = tmp_path / "encrypted.pdf"
    with enc_pdf.open("wb") as handle:
        enc_writer.write(handle)

    with pytest.raises(ValueError, match="encrypted"):
        split_pdf_for_notebook(pdf_path=enc_pdf, out_dir=tmp_path / "enc_out")

    blank_writer = PdfWriter()
    _ = blank_writer.add_blank_page(width=612, height=792)
    blank_pdf = tmp_path / "scanned.pdf"
    with blank_pdf.open("wb") as handle:
        blank_writer.write(handle)

    blank_parts = split_pdf_for_notebook(
        pdf_path=blank_pdf, out_dir=tmp_path / "blank_out"
    )
    assert len(blank_parts) == 1
    assert blank_parts[0].has_extractable_text is False
    captured = capsys.readouterr()
    assert "no extractable text" in captured.err


@pytest.mark.integration
def test_cli_entrypoints_and_outputs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify CLI main() across list, single, notebook-split, and error modes."""
    pdf_path = _build_structured_pdf(tmp_path / "cli_manual.pdf", words_per_page=25)

    # 1. Missing required mode returns exit status 2.
    assert main([]) == 2

    # 2. --list-bookmarks
    assert main(["--pdf", str(pdf_path), "--list-bookmarks", "--max-depth", "0"]) == 0
    list_out = capsys.readouterr().out
    assert "2 Virtualization & MMU" in list_out
    assert "1.1 First Subsection" not in list_out

    # 3. Single-file slice
    single_out = tmp_path / "single.pdf"
    assert (
        main([
            "--pdf",
            str(pdf_path),
            "--prefix",
            "2 Virtualization",
            "--out",
            str(single_out),
        ])
        == 0
    )
    assert len(PdfReader(str(single_out)).pages) == 4

    # 4. --split-for-notebook emits parts, manifest.json, and README.md
    nb_dir = tmp_path / "nb_out"
    rc = main([
        "--pdf",
        str(pdf_path),
        "--split-for-notebook",
        "--out-dir",
        str(nb_dir),
        "--max-words",
        "140",
        "--max-mib",
        "5",
        "--max-pages",
        "4",
    ])
    assert rc == 0
    manifest_path = nb_dir / "manifest.json"
    readme_path = nb_dir / "README.md"
    assert manifest_path.is_file()
    assert readme_path.is_file()

    manifest = cast("dict[str, object]", json.loads(manifest_path.read_text("utf-8")))
    assert manifest["total_output_pages"] == 13
    assert manifest["fits_free_tier_50_sources"] is True
    assert "Gemini Notebook Split Index" in readme_path.read_text("utf-8")


@pytest.mark.regression
def test_large_named_destinations_override_limit(tmp_path: Path) -> None:
    """Verify _large_pdf_configuration prevents pypdf 7.3+ LimitReachedError."""
    writer = PdfWriter()
    for p in range(4):
        _append_text_page(writer, _make_words(f"p{p}", 20))
    _ = writer.add_outline_item(title="A1 Overview", page_number=0, parent=None)

    # Inject 5 named destinations into the catalog /Dests dictionary.
    dests = DictionaryObject()
    target_ref = writer.pages[0].indirect_reference
    assert target_ref is not None
    for idx in range(5):
        dests[NameObject(f"/dest_{idx}")] = ArrayObject([
            target_ref,
            NameObject("/Fit"),
        ])
    writer._root_object[NameObject("/Dests")] = writer._add_object(dests)
    _ = Fit.fit()
    _ = TextStringObject("ok")

    pdf_path = tmp_path / "many_dests.pdf"
    with pdf_path.open("wb") as handle:
        _ = writer.write(handle)

    # Simulate an outer low cap (2 < 5) that would trigger LimitReachedError
    # unless collect_bookmarks / split_pdf_for_notebook apply _large_pdf_configuration.
    with pypdf.apply_configuration(named_destinations_maximum_entries=2):
        reader = PdfReader(str(pdf_path))
        entries = collect_bookmarks(reader)
        assert len(entries) == 1
        parts = split_pdf_for_notebook(
            pdf_path=pdf_path,
            out_dir=tmp_path / "dest_parts",
            name_prefix="DDI_TEST",
        )
        assert len(parts) == 1
        assert parts[0].output_name == "DDI_TEST_part01_of_01_A1.pdf"


def _build_arm_like_manual(out_path: Path) -> Path:
    """Build a 28-page Arm-style PDF with Part dividers and instruction mnemonics.

    Args:
        out_path: Destination path for the synthetic manual.

    Returns:
        Written ``out_path`` containing 28 pages and nested bookmarks.
    """
    writer = PdfWriter()
    for p in range(2):
        _append_text_page(writer, _make_words(f"pref{p}", 30))
    _ = writer.add_outline_item(title="Preface", page_number=0, parent=None)

    for letter, ch_title in (
        ("A", "A1 System Memory Model"),
        ("B", "B1 Virtual Memory Translation"),
    ):
        div_pg = len(writer.pages)
        _append_text_page(writer, [letter, "Part", "Divider"])
        _ = writer.add_outline_item(
            title=f"{letter} Arm Architecture Part",
            page_number=div_pg,
            parent=None,
        )
        ch_pg = len(writer.pages)
        for p in range(4):
            _append_text_page(writer, _make_words(f"{letter}{p}", 35))
        _ = writer.add_outline_item(title=ch_title, page_number=ch_pg, parent=None)

    c6_pg = len(writer.pages)
    mnemonics = (
        "ABS",
        "ADD",
        "AND",
        "BRK",
        "CBNZ",
        "EOR",
        "LDR",
        "MOV",
        "NOP",
        "RET",
        "SUB",
        "YIELD",
    )
    for mnem in mnemonics:
        _append_text_page(writer, _make_words(f"c6_{mnem}", 40))
    c6_ref = writer.add_outline_item(
        title="C6 A64 Base Instruction Descriptions",
        page_number=c6_pg,
        parent=None,
    )
    c62_ref = writer.add_outline_item(
        title="C6.2 Alphabetical list of A64 base instructions",
        page_number=c6_pg,
        parent=c6_ref,
    )
    for idx, mnem in enumerate(mnemonics):
        _ = writer.add_outline_item(
            title=f"C6.2.{idx + 1} {mnem}, Instruction variant",
            page_number=c6_pg + idx,
            parent=c62_ref,
        )

    k1_pg = len(writer.pages)
    for p in range(2):
        _append_text_page(writer, _make_words(f"k1p{p}", 30))
    _ = writer.add_outline_item(
        title="K1 Barrier Litmus Tests",
        page_number=k1_pg,
        parent=None,
    )
    gl_pg = len(writer.pages)
    for p in range(2):
        _append_text_page(writer, _make_words(f"gl{p}", 25))
    _ = writer.add_outline_item(title="Glossary", page_number=gl_pg, parent=None)

    with out_path.open("wb") as handle:
        _ = writer.write(handle)
    return out_path


@pytest.mark.integration
def test_sampled_grid_part_dividers_and_section_slugs(tmp_path: Path) -> None:
    """Verify >20-page grid sampling, Part divider coalescing, and mnemonic slugs."""
    pdf_path = _build_arm_like_manual(tmp_path / "arm_like.pdf")

    out_dir = tmp_path / "sliced"
    rc = main([
        "--pdf",
        str(pdf_path),
        "--split-for-notebook",
        "--out-dir",
        str(out_dir),
        "--word-count-mode",
        "sampled",
        "--max-pages",
        "8",
        "--name-prefix",
        "DDI0487M_d",
    ])
    assert rc == 0

    manifest = cast(
        "dict[str, object]",
        json.loads((out_dir / "manifest.json").read_text("utf-8")),
    )
    assert manifest["total_output_pages"] == 28
    raw_parts = cast("list[dict[str, object]]", manifest["parts"])
    names = [cast("str", p["output_name"]) for p in raw_parts]
    assert all(name.startswith("DDI0487M_d_part") for name in names)
    assert any("C6_2" in name and "_to_" in name for name in names)
    assert any("Glossary" in name for name in names)
    assert all(
        "$" not in name and "~" not in name and " " not in name for name in names
    )

    # Also verify --no-section-slugs opt-out flag.
    plain_dir = tmp_path / "plain"
    assert (
        main([
            "--pdf",
            str(pdf_path),
            "--split-for-notebook",
            "--out-dir",
            str(plain_dir),
            "--max-pages",
            "15",
            "--name-prefix",
            "DDI",
            "--no-section-slugs",
        ])
        == 0
    )
    plain_pdfs = sorted(p.name for p in plain_dir.glob("*.pdf"))
    assert plain_pdfs[0].startswith("DDI_part01_of_")
    assert plain_pdfs[0].endswith(".pdf")
    assert len(plain_pdfs[0]) == len("DDI_part01_of_03.pdf")


@pytest.mark.unit
def test_skill_markdown_and_pixi_task_wiring() -> None:
    """Verify migrated skill frontmatter, negative trigger, relative link, and pixi task."""
    repo_root = Path(__file__).resolve().parent.parent
    skill_md = repo_root / "skills" / "pdf-notebook-splitter" / "SKILL.md"
    assert skill_md.is_file()

    content = skill_md.read_text(encoding="utf-8")
    assert content.startswith("---\n")
    _, rest = content.split("---\n", 1)
    raw_yaml, body = rest.split("\n---\n", 1)
    frontmatter = cast("dict[str, object]", yaml.safe_load(raw_yaml))

    assert frontmatter.get("name") == "pdf-notebook-splitter"
    description = str(frontmatter.get("description", ""))
    assert "Do NOT use for" in description
    assert "../../scripts/pdf_notebook_splitter.py" in body
    assert "pixi run split-pdf" in body
    assert "tests/test_pdf_notebook_splitter.py" in body
    assert "scripts/tools/pdf_notebook_splitter.py" not in body
    assert "tests/python/test_pdf_notebook_splitter.py" not in body

    pixi_cfg = tomllib.loads((repo_root / "pixi.toml").read_text(encoding="utf-8"))
    tasks = cast("dict[str, object]", pixi_cfg["tasks"])
    assert tasks.get("split-pdf") == "python scripts/pdf_notebook_splitter.py"
