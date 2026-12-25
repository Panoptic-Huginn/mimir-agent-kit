#!/usr/bin/env python3
"""Split and slice large Arm/SPARK PDFs for December 2026 Gemini Notebook.

Supports two primary workflows:

1. **Gemini Notebook Auto-Chunking (``--split-for-notebook``):**
   Partitions huge manuals along bookmark boundaries (and page boundaries when
   needed) into upload-ready PDF parts staying well beneath December 2026
   Gemini Notebook (NotebookLM) hard limits (``500,000`` words and ``200 MB``
   per source), with strict post-write byte-size bisection, extractable-text
   verification, preserved outlines, JSON manifest, and Markdown index.

2. **Named Bookmark & Batch Slicing (``--prefix`` / ``--regex`` / ``--config``):**
   Inspects document outlines (``--list-bookmarks``) or extracts targeted
   chapters/registers into standalone bookmark-preserved PDF bundles.
"""

import argparse
import datetime
import hashlib
import json
import logging
import math
import re
import sys
import textwrap
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

import pypdf
from pypdf import PdfReader, PdfWriter
from pypdf.generic import Destination, IndirectObject


if TYPE_CHECKING:
    from pypdf.types import OutlineType


TOOL_VERSION = "1.2.0"
MAX_PRESERVED_RELATIVE_DEPTH = 2
LARGE_PDF_MAX_ENTRIES = 5_000_000
MAX_SECTION_SLUG_LENGTH = 64

# Verified December 2026 Gemini Notebook (NotebookLM) per-source hard ceilings.
GEMINI_NOTEBOOK_HARD_MAX_WORDS = 500_000
GEMINI_NOTEBOOK_HARD_MAX_BYTES = 200_000_000
GEMINI_NOTEBOOK_FREE_MAX_SOURCES = 50

# Conservative default budgets leaving >=2x headroom for dense tables/hex dumps.
DEFAULT_SAFE_MAX_WORDS = 250_000
DEFAULT_SAFE_MAX_BYTES = 40 * 1024 * 1024
DEFAULT_SAFE_MAX_PAGES = 600
TOKENS_PER_WORD_ESTIMATE = 1.4
SAMPLE_PAGE_TARGET = 20
MAX_DOCUMENT_SAMPLE_PAGES = 400
MIN_PAGES_PER_GRID_SAMPLE = 40
SAMPLE_SAFETY_MULTIPLIER = 1.25
BYTES_PER_MIB = 1024 * 1024
PART_DIVIDER_MAX_PAGES = 2
PART_DIVIDER_MAX_WORDS = 250

_SECTION_CODE_RE = re.compile(r"^([A-Z]?\d+(?:\.\d+)*)\b\s*(.*)$")
_PART_DIVIDER_RE = re.compile(r"^(?:[A-Z]|Part\s+[A-Z0-9IVX]+)\s+\S")
_MAJOR_LETTER_RE = re.compile(r"^([A-Z])(?:\d+\b|\s+[A-Z])")
_MNEMONIC_HEAD_RE = re.compile(r"^[A-Z0-9_]{2,}(?:\|[A-Z0-9_]+)*$")
_SLUG_STOPWORDS: frozenset[str] = frozenset({
    "a",
    "about",
    "additional",
    "alphabetical",
    "an",
    "and",
    "architecture",
    "arm",
    "armv8",
    "armv9",
    "by",
    "common",
    "complete",
    "defined",
    "description",
    "descriptions",
    "extension",
    "extensions",
    "for",
    "from",
    "general",
    "implementation",
    "implementations",
    "in",
    "information",
    "introduction",
    "level",
    "list",
    "manual",
    "mechanism",
    "mechanisms",
    "of",
    "on",
    "operation",
    "or",
    "overview",
    "profile",
    "recommended",
    "recommendations",
    "reference",
    "requirements",
    "set",
    "sets",
    "specification",
    "state",
    "states",
    "summary",
    "support",
    "supported",
    "the",
    "to",
    "use",
    "using",
    "view",
    "with",
})

type OutlineSequence = Sequence[Destination | OutlineSequence]
type WordCountMode = Literal["exact", "sampled"]


@dataclass(slots=True, frozen=True, kw_only=True)
class BookmarkEntry:
    """Flattened PDF bookmark entry with resolved 0-based page span."""

    index: int
    depth: int
    title: str
    normalized_title: str
    start_page: int
    end_page_exclusive: int
    parent_index: int | None


@dataclass(slots=True, frozen=True, kw_only=True)
class SectionSelector:
    """Bookmark selector matching either a prefix or regular expression."""

    kind: Literal["prefix", "regex"]
    pattern: str


@dataclass(slots=True, frozen=True, kw_only=True)
class SliceBundleSpec:
    """Declarative specification for one extracted PDF bundle."""

    output_name: str
    source_pdf: str
    dr_module: str
    title: str
    description: str
    selectors: tuple[SectionSelector, ...]


@dataclass(slots=True, frozen=True, kw_only=True)
class ExtractedSectionRecord:
    """Audit record describing one extracted section inside a bundle."""

    selector: str
    matched_title: str
    depth: int
    source_start_page: int
    source_end_page: int
    output_start_page: int
    output_end_page: int
    page_count: int


@dataclass(slots=True, frozen=True, kw_only=True)
class BundleResult:
    """Output metadata and integrity digest for a generated PDF bundle."""

    output_name: str
    dr_module: str
    title: str
    description: str
    source_pdf: str
    source_total_pages: int
    output_pages: int
    size_bytes: int
    sha256: str
    sections: tuple[ExtractedSectionRecord, ...]


@dataclass(slots=True, frozen=True, kw_only=True)
class NotebookBudget:
    """Per-part budget constraints bounded below Gemini Notebook ceilings."""

    max_words: int = DEFAULT_SAFE_MAX_WORDS
    max_bytes: int = DEFAULT_SAFE_MAX_BYTES
    max_pages: int | None = DEFAULT_SAFE_MAX_PAGES
    word_count_mode: WordCountMode = "exact"

    def __post_init__(self) -> None:
        """Validate that budgets are positive and within Gemini Notebook limits.

        Raises:
            ValueError: If any budget field is non-positive or exceeds hard limits.
        """
        if not 0 < self.max_words <= GEMINI_NOTEBOOK_HARD_MAX_WORDS:
            raise ValueError(
                f"max_words must be in 1..{GEMINI_NOTEBOOK_HARD_MAX_WORDS:,}; "
                f"got {self.max_words}."
            )
        if not 0 < self.max_bytes <= GEMINI_NOTEBOOK_HARD_MAX_BYTES:
            raise ValueError(
                f"max_bytes must be in 1..{GEMINI_NOTEBOOK_HARD_MAX_BYTES:,}; "
                f"got {self.max_bytes}."
            )
        if self.max_pages is not None and self.max_pages <= 0:
            raise ValueError(
                f"max_pages must be positive or None; got {self.max_pages}."
            )


@dataclass(slots=True, frozen=True, kw_only=True)
class ChunkPartResult:
    """Metadata and budget telemetry for one Gemini Notebook upload chunk."""

    part_number: int
    total_parts: int
    output_name: str
    source_pdf: str
    source_start_page: int
    source_end_page: int
    page_count: int
    word_count: int
    estimated_tokens: int
    size_bytes: int
    sha256: str
    has_extractable_text: bool
    top_bookmarks: tuple[str, ...]


@dataclass(slots=True, frozen=True, kw_only=True)
class _OutlineWalkContext:
    """Shared lookup state while traversing a PDF outline tree."""

    reader: PdfReader
    page_id_to_index: Mapping[int, int]
    raw_entries: list[tuple[int, str, int, int | None]]


@dataclass(slots=True, frozen=True, kw_only=True)
class _AtomicSpan:
    """Contiguous source page interval [start_page, end_page_exclusive)."""

    start_page: int
    end_page_exclusive: int
    word_count: int
    title: str | None


@dataclass(slots=True, frozen=True, kw_only=True)
class _RawWrittenPart:
    """Temporary written PDF part before deterministic final numbering."""

    temp_path: Path
    start_page: int
    end_page_exclusive: int
    word_count: int
    size_bytes: int
    has_extractable_text: bool
    top_bookmarks: tuple[str, ...]


@contextmanager
def _large_pdf_configuration() -> Generator[None]:
    """Raise pypdf structural DoS caps for large multi-thousand-page manuals.

    Arm Architecture Reference Manuals (such as ``DDI0487M_d``, 17,150 pages
    and 362,864 named destinations) exceed ``pypdf`` 7.3+ default 100,000-entry
    limits on named destinations, outlines, arrays, and dictionaries.

    Yields:
        Control inside the elevated ``pypdf`` structural limit context.
    """
    with pypdf.apply_configuration(
        named_destinations_maximum_entries=LARGE_PDF_MAX_ENTRIES,
        outline_maximum_entries=LARGE_PDF_MAX_ENTRIES,
        array_maximum_element_count=LARGE_PDF_MAX_ENTRIES,
        dictionary_maximum_element_count=LARGE_PDF_MAX_ENTRIES,
        page_tree_maximum_entries=LARGE_PDF_MAX_ENTRIES,
        annotations_maximum_per_page=LARGE_PDF_MAX_ENTRIES,
    ):
        yield


@contextmanager
def _quiet_pypdf_logger() -> Generator[None]:
    """Silence non-fatal pypdf font warnings during bulk text extraction.

    Yields:
        Control inside the suppressed logging context.
    """
    logger = logging.getLogger("pypdf")
    previous_level = logger.level
    logger.setLevel(logging.ERROR)
    try:
        yield
    finally:
        logger.setLevel(previous_level)


def normalize_bookmark_title(title: str) -> str:
    """Normalize typographic quotes and whitespace in a PDF bookmark title.

    Args:
        title: Raw bookmark title string from a PDF outline entry.

    Returns:
        Normalized single-spaced ASCII-quote title string.
    """
    translated = title.translate({
        0x2018: "'",
        0x2019: "'",
        0x201C: '"',
        0x201D: '"',
        0x2013: "-",
        0x2014: "-",
    })
    return " ".join(translated.split())


def _build_page_id_map(reader: PdfReader) -> dict[int, int]:
    """Map PDF indirect object IDs to 0-based page indices.

    Args:
        reader: Open ``PdfReader`` instance.

    Returns:
        Mapping from PDF indirect object ID to 0-based page index.
    """
    mapping: dict[int, int] = {}
    for page_idx, page in enumerate(reader.pages):
        indirect = page.indirect_reference
        if indirect is not None:
            mapping[indirect.idnum] = page_idx
    return mapping


def _resolve_destination_page(
    reader: PdfReader,
    item: Destination,
    page_id_to_index: Mapping[int, int],
) -> int:
    """Resolve a Destination to a 0-based page index, or -1 if unresolvable.

    Args:
        reader: Open ``PdfReader`` instance.
        item: Bookmark ``Destination`` entry.
        page_id_to_index: Precomputed indirect ID to page index lookup table.

    Returns:
        Zero-based page index, or ``-1`` if the destination has no page.
    """
    page_ref = item.page
    if isinstance(page_ref, IndirectObject) and page_ref.idnum in page_id_to_index:
        return page_id_to_index[page_ref.idnum]
    resolved = reader.get_destination_page_number(item)
    return resolved if resolved is not None else -1


def _walk_outline_nodes(
    ctx: _OutlineWalkContext,
    nodes: OutlineSequence,
    *,
    depth: int = 0,
    parent_index: int | None = None,
) -> None:
    """Recursively flatten nested pypdf outline entries in document order."""
    last_sibling_index = parent_index
    for item in nodes:
        if isinstance(item, Destination):
            raw_title = (item.title or "").strip()
            page_idx = _resolve_destination_page(
                ctx.reader,
                item,
                ctx.page_id_to_index,
            )
            current_idx = len(ctx.raw_entries)
            ctx.raw_entries.append((depth, raw_title, page_idx, parent_index))
            last_sibling_index = current_idx
        else:
            _walk_outline_nodes(
                ctx,
                item,
                depth=depth + 1,
                parent_index=last_sibling_index,
            )


def _compute_end_page_exclusive(
    raw_entries: Sequence[tuple[int, str, int, int | None]],
    entry_index: int,
    total_pages: int,
) -> int:
    """Compute exclusive end page for bookmark ``entry_index``.

    Args:
        raw_entries: Flattened ``(depth, title, start_page, parent_index)`` rows.
        entry_index: Index of the bookmark whose end page is computed.
        total_pages: Total number of pages in the PDF document.

    Returns:
        Exclusive 0-based end page index, or ``-1`` for unpaged bookmarks.
    """
    depth, _, start_page, _ = raw_entries[entry_index]
    if start_page < 0:
        return -1
    next_start = total_pages
    for next_depth, _, cand_start, _ in raw_entries[entry_index + 1 :]:
        if next_depth <= depth and cand_start >= start_page:
            next_start = cand_start
            break
    return min(total_pages, max(start_page + 1, next_start))


def collect_bookmarks(reader: PdfReader) -> list[BookmarkEntry]:
    """Extract a flattened, span-annotated bookmark table from a PDF reader.

    Args:
        reader: Open ``pypdf.PdfReader`` instance.

    Returns:
        Ordered list of ``BookmarkEntry`` records covering the full outline tree.
    """
    with _large_pdf_configuration():
        total_pages = len(reader.pages)
        page_id_to_index = _build_page_id_map(reader)
        raw_entries: list[tuple[int, str, int, int | None]] = []
        outline: OutlineType = reader.outline
        ctx = _OutlineWalkContext(
            reader=reader,
            page_id_to_index=page_id_to_index,
            raw_entries=raw_entries,
        )
        _walk_outline_nodes(ctx, outline)

    entries: list[BookmarkEntry] = []
    for idx, (depth, title, start_page, parent_idx) in enumerate(raw_entries):
        end_excl = _compute_end_page_exclusive(raw_entries, idx, total_pages)
        entries.append(
            BookmarkEntry(
                index=idx,
                depth=depth,
                title=title,
                normalized_title=normalize_bookmark_title(title),
                start_page=start_page,
                end_page_exclusive=end_excl,
                parent_index=parent_idx,
            )
        )
    return entries


def filter_bookmarks(
    entries: Sequence[BookmarkEntry],
    *,
    max_depth: int | None = None,
    text_filter: str | None = None,
) -> list[BookmarkEntry]:
    """Filter bookmark entries by depth and case-insensitive substring.

    Args:
        entries: Complete bookmark list from ``collect_bookmarks``.
        max_depth: Optional inclusive maximum nesting depth.
        text_filter: Optional case-insensitive substring to match.

    Returns:
        Filtered list of matching ``BookmarkEntry`` records.
    """
    needle = normalize_bookmark_title(text_filter).casefold() if text_filter else None
    matched: list[BookmarkEntry] = []
    for entry in entries:
        if max_depth is not None and entry.depth > max_depth:
            continue
        if needle is not None and needle not in entry.normalized_title.casefold():
            continue
        matched.append(entry)
    return matched


def resolve_selector(
    entries: Sequence[BookmarkEntry],
    selector: SectionSelector,
) -> BookmarkEntry:
    """Resolve a prefix or regex selector to exactly one bookmark entry.

    Args:
        entries: Ordered bookmark entries from ``collect_bookmarks``.
        selector: Prefix or regex selector specification.

    Returns:
        The unique matching ``BookmarkEntry``.

    Raises:
        ValueError: If zero or multiple bookmarks match, or page is invalid.
    """
    norm_pattern = normalize_bookmark_title(selector.pattern)
    if selector.kind == "prefix":
        matches = [e for e in entries if e.normalized_title.startswith(norm_pattern)]
    else:
        compiled = re.compile(selector.pattern)
        matches = [e for e in entries if compiled.search(e.normalized_title)]

    if not matches:
        raise ValueError(
            f"Selector {selector.kind}:{selector.pattern!r} matched 0 bookmarks."
        )
    if len(matches) > 1:
        candidates = ", ".join(
            f"[d={m.depth} p.{m.start_page + 1}] {m.title!r}" for m in matches[:6]
        )
        raise ValueError(
            f"Selector {selector.kind}:{selector.pattern!r} matched "
            f"{len(matches)} bookmarks (expected 1): {candidates}"
        )

    chosen = matches[0]
    if chosen.start_page < 0 or chosen.end_page_exclusive <= chosen.start_page:
        raise ValueError(
            f"Matched bookmark {chosen.title!r} has invalid page range "
            f"[{chosen.start_page}, {chosen.end_page_exclusive})."
        )
    return chosen


def _add_section_outline(
    *,
    writer: PdfWriter,
    entries: Sequence[BookmarkEntry],
    root: BookmarkEntry,
    output_offset: int,
) -> None:
    """Add root and bounded subtree bookmarks remapped to output page offsets."""
    root_ref = writer.add_outline_item(
        title=root.title,
        page_number=output_offset,
        parent=None,
    )
    outline_refs: dict[int, IndirectObject] = {root.index: root_ref}

    for child in entries[root.index + 1 :]:
        if child.depth <= root.depth:
            break
        rel_depth = child.depth - root.depth
        if rel_depth > MAX_PRESERVED_RELATIVE_DEPTH:
            continue
        if child.start_page < root.start_page:
            continue
        if child.start_page >= root.end_page_exclusive:
            continue
        parent_ref = (
            outline_refs.get(child.parent_index, root_ref)
            if child.parent_index is not None
            else root_ref
        )
        child_page = output_offset + (child.start_page - root.start_page)
        outline_refs[child.index] = writer.add_outline_item(
            title=child.title,
            page_number=child_page,
            parent=parent_ref,
        )


def _add_span_outlines(
    *,
    writer: PdfWriter,
    entries: Sequence[BookmarkEntry],
    start_page: int,
    end_page_exclusive: int,
) -> tuple[str, ...]:
    """Reconstruct bookmarks inside ``[start_page, end_page_exclusive)``.

    Args:
        writer: Target ``PdfWriter`` holding pages ``[start_page, end_page_exclusive)``.
        entries: Complete source bookmark table.
        start_page: Zero-based inclusive start page in source PDF.
        end_page_exclusive: Zero-based exclusive end page in source PDF.

    Returns:
        Up to 8 top-most bookmark titles falling inside this chunk.
    """
    in_range = [
        entry
        for entry in entries
        if start_page <= entry.start_page < end_page_exclusive
    ]
    if not in_range:
        return ()

    min_depth = min(entry.depth for entry in in_range)
    outline_refs: dict[int, IndirectObject] = {}
    top_titles: list[str] = []

    for entry in in_range:
        if entry.depth - min_depth > MAX_PRESERVED_RELATIVE_DEPTH:
            continue
        parent_ref = (
            outline_refs.get(entry.parent_index)
            if entry.parent_index is not None
            else None
        )
        outline_refs[entry.index] = writer.add_outline_item(
            title=entry.title,
            page_number=entry.start_page - start_page,
            parent=parent_ref,
        )
        if entry.depth == min_depth and len(top_titles) < 8:
            top_titles.append(entry.title)

    return tuple(top_titles)


def _compute_sha256(path: Path) -> str:
    """Return lowercase hexadecimal SHA-256 digest of a file.

    Args:
        path: Existing file path to hash.

    Returns:
        Lowercase 64-character hexadecimal SHA-256 digest.
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


class _PageWordCounter:
    """Cached page-level word counter supporting exact and O(1) grid-sampled modes."""

    def __init__(self, reader: PdfReader, mode: WordCountMode) -> None:
        self._reader = reader
        self._mode: WordCountMode = mode
        self._cache: dict[int, int] = {}
        self._total_pages = len(reader.pages)
        self._sampled_prefix: tuple[int, ...] | None = (
            self._build_sampled_prefix()
            if mode == "sampled" and self._total_pages > SAMPLE_PAGE_TARGET
            else None
        )

    def _build_sampled_prefix(self) -> tuple[int, ...]:
        """Precompute a conservative piecewise-sampled cumulative word table.

        Samples up to ``MAX_DOCUMENT_SAMPLE_PAGES`` evenly spaced pages across
        large manuals so nested instruction/register subdivisions query span word
        estimates in O(1) time without falling back to full-document extraction.

        Returns:
            Cumulative integer word prefix array of length ``total_pages + 1``.
        """
        scaled = max(
            SAMPLE_PAGE_TARGET,
            min(
                MAX_DOCUMENT_SAMPLE_PAGES,
                self._total_pages // MIN_PAGES_PER_GRID_SAMPLE,
            ),
        )
        target = min(self._total_pages, scaled)
        sample_indices = sorted({
            (i * (self._total_pages - 1)) // max(1, target - 1) for i in range(target)
        })
        sample_words = [self.page_words(idx) for idx in sample_indices]

        prefix = [0] * (self._total_pages + 1)
        pos = 0
        for page_idx in range(self._total_pages):
            while pos + 1 < len(sample_indices) and abs(
                sample_indices[pos + 1] - page_idx
            ) <= abs(sample_indices[pos] - page_idx):
                pos += 1
            est_words = math.ceil(sample_words[pos] * SAMPLE_SAFETY_MULTIPLIER)
            prefix[page_idx + 1] = prefix[page_idx] + est_words
        return tuple(prefix)

    def page_words(self, page_idx: int) -> int:
        """Return extracted word count for a single 0-based page index.

        Args:
            page_idx: Zero-based page index in ``reader``.

        Returns:
            Whitespace-delimited word count on the page.
        """
        cached = self._cache.get(page_idx)
        if cached is not None:
            return cached
        with _quiet_pypdf_logger():
            text = self._reader.pages[page_idx].extract_text() or ""
        count = len(text.split())
        self._cache[page_idx] = count
        return count

    def span_words(self, start_page: int, end_page_exclusive: int) -> int:
        """Count or conservatively estimate words across ``[start_page, end_page_exclusive)``.

        Args:
            start_page: Zero-based inclusive start page.
            end_page_exclusive: Zero-based exclusive end page.

        Returns:
            Exact word count, or O(1) conservative grid-sampled estimate.
        """
        if end_page_exclusive <= start_page:
            return 0
        if self._sampled_prefix is not None:
            return (
                self._sampled_prefix[end_page_exclusive]
                - self._sampled_prefix[start_page]
            )
        return sum(
            self.page_words(idx) for idx in range(start_page, end_page_exclusive)
        )

    def span_has_text(self, start_page: int, end_page_exclusive: int) -> bool:
        """Return whether at least one page in the span has extractable text.

        Args:
            start_page: Zero-based inclusive start page.
            end_page_exclusive: Zero-based exclusive end page.

        Returns:
            ``True`` when any page in ``[start_page, end_page_exclusive)`` has words.
        """
        if any(
            self._cache.get(idx, 0) > 0 for idx in range(start_page, end_page_exclusive)
        ):
            return True
        return any(
            self.page_words(idx) > 0 for idx in range(start_page, end_page_exclusive)
        )


def _build_contiguous_top_spans(
    entries: Sequence[BookmarkEntry],
    total_pages: int,
    counter: _PageWordCounter,
) -> list[_AtomicSpan]:
    """Partition ``[0, total_pages)`` into contiguous top-level spans.

    Args:
        entries: Source document bookmark entries.
        total_pages: Total number of pages in the source PDF.
        counter: Cached page word counter.

    Returns:
        Contiguous, non-overlapping spans covering ``[0, total_pages)``.
    """
    if total_pages <= 0:
        return []
    top_entries = [
        entry
        for entry in entries
        if entry.depth == 0 and 0 <= entry.start_page < total_pages
    ]
    if not top_entries:
        return [
            _AtomicSpan(
                start_page=0,
                end_page_exclusive=total_pages,
                word_count=counter.span_words(0, total_pages),
                title=None,
            )
        ]

    spans: list[_AtomicSpan] = []
    cursor = 0
    for idx, entry in enumerate(top_entries):
        if entry.start_page > cursor:
            spans.append(
                _AtomicSpan(
                    start_page=cursor,
                    end_page_exclusive=entry.start_page,
                    word_count=counter.span_words(cursor, entry.start_page),
                    title="Front Matter" if cursor == 0 else None,
                )
            )
            cursor = entry.start_page

        next_start = total_pages
        for later in top_entries[idx + 1 :]:
            if later.start_page > cursor:
                next_start = later.start_page
                break
        if next_start <= cursor:
            continue
        spans.append(
            _AtomicSpan(
                start_page=cursor,
                end_page_exclusive=next_start,
                word_count=counter.span_words(cursor, next_start),
                title=entry.title,
            )
        )
        cursor = next_start

    if cursor < total_pages:
        spans.append(
            _AtomicSpan(
                start_page=cursor,
                end_page_exclusive=total_pages,
                word_count=counter.span_words(cursor, total_pages),
                title=None,
            )
        )
    return spans


def _find_child_split_points(
    entries: Sequence[BookmarkEntry],
    start_page: int,
    end_page_exclusive: int,
    min_depth: int,
) -> tuple[list[int], dict[int, str], int] | None:
    """Find shallowest nested bookmark boundaries strictly inside ``(start, end)``.

    Args:
        entries: Source document bookmark entries.
        start_page: Zero-based inclusive start page.
        end_page_exclusive: Zero-based exclusive end page.
        min_depth: Minimum bookmark depth to consider.

    Returns:
        Tuple of ``(split_points, split_titles, used_depth)`` or ``None``.
    """
    candidates = [
        entry
        for entry in entries
        if entry.depth >= min_depth
        and start_page < entry.start_page < end_page_exclusive
    ]
    if not candidates:
        return None

    chosen_depth = min(entry.depth for entry in candidates)
    split_titles: dict[int, str] = {}
    for entry in candidates:
        if entry.depth == chosen_depth and entry.start_page not in split_titles:
            split_titles[entry.start_page] = entry.title
    split_points = sorted(split_titles)
    return (split_points, split_titles, chosen_depth)


def _split_leaf_span_by_pages(
    span: _AtomicSpan,
    budget: NotebookBudget,
    counter: _PageWordCounter,
) -> list[_AtomicSpan]:
    """Split an oversized leaf span along balanced page boundaries.

    Args:
        span: Leaf span exceeding word or page budget.
        budget: Active ``NotebookBudget`` configuration.
        counter: Cached page word counter.

    Returns:
        Sub-spans respecting word and page limits.

    Raises:
        ValueError: If a single page exceeds ``budget.max_words``.
    """
    page_count = span.end_page_exclusive - span.start_page
    if page_count <= 1:
        raise ValueError(
            f"Single page {span.start_page + 1} has {span.word_count:,} words, "
            f"exceeding max_words={budget.max_words:,}."
        )

    word_chunks = (
        math.ceil(span.word_count / budget.max_words)
        if span.word_count > budget.max_words
        else 1
    )
    page_chunks = (
        math.ceil(page_count / budget.max_pages)
        if budget.max_pages is not None and page_count > budget.max_pages
        else 1
    )
    num_chunks = min(page_count, max(word_chunks, page_chunks, 2))
    base_len, remainder = divmod(page_count, num_chunks)

    sub_spans: list[_AtomicSpan] = []
    cursor = span.start_page
    for idx in range(num_chunks):
        chunk_pages = base_len + (1 if idx < remainder else 0)
        end_excl = cursor + chunk_pages
        words = counter.span_words(cursor, end_excl)
        piece = _AtomicSpan(
            start_page=cursor,
            end_page_exclusive=end_excl,
            word_count=words,
            title=span.title if idx == 0 else None,
        )
        exceeds_words = words > budget.max_words
        exceeds_pages = budget.max_pages is not None and chunk_pages > budget.max_pages
        if exceeds_words or exceeds_pages:
            sub_spans.extend(_split_leaf_span_by_pages(piece, budget, counter))
        else:
            sub_spans.append(piece)
        cursor = end_excl
    return sub_spans


def _subdivide_span(
    *,
    span: _AtomicSpan,
    entries: Sequence[BookmarkEntry],
    budget: NotebookBudget,
    counter: _PageWordCounter,
    min_child_depth: int,
) -> list[_AtomicSpan]:
    """Recursively subdivide ``span`` at child bookmarks until within budget.

    Args:
        span: Source page span to check and subdivide if oversized.
        entries: Complete document bookmark entries.
        budget: Active ``NotebookBudget`` configuration.
        counter: Cached page word counter.
        min_child_depth: Minimum outline depth for child splitting.

    Returns:
        Ordered list of atomic spans within word and page constraints.
    """
    page_count = span.end_page_exclusive - span.start_page
    fits_words = span.word_count <= budget.max_words
    fits_pages = budget.max_pages is None or page_count <= budget.max_pages
    if fits_words and fits_pages:
        return [span]

    child_split = _find_child_split_points(
        entries,
        span.start_page,
        span.end_page_exclusive,
        min_child_depth,
    )
    if child_split is None:
        return _split_leaf_span_by_pages(span, budget, counter)

    split_points, split_titles, used_depth = child_split
    boundaries = [span.start_page, *split_points, span.end_page_exclusive]
    results: list[_AtomicSpan] = []
    for idx in range(len(boundaries) - 1):
        sub_start = boundaries[idx]
        sub_end = boundaries[idx + 1]
        sub_title = span.title if idx == 0 else split_titles.get(sub_start)
        sub_span = _AtomicSpan(
            start_page=sub_start,
            end_page_exclusive=sub_end,
            word_count=counter.span_words(sub_start, sub_end),
            title=sub_title,
        )
        results.extend(
            _subdivide_span(
                span=sub_span,
                entries=entries,
                budget=budget,
                counter=counter,
                min_child_depth=used_depth + 1,
            )
        )
    return results


def _span_fits_budget(
    *,
    start_page: int,
    end_page_exclusive: int,
    word_count: int,
    budget: NotebookBudget,
    source_bytes: int,
    total_pages: int,
) -> bool:
    """Return whether ``[start_page, end_page_exclusive)`` fits word, page, and byte caps."""
    pages = end_page_exclusive - start_page
    est_bytes = (
        int(source_bytes * (pages / total_pages))
        if source_bytes > 0 and total_pages > 0
        else 0
    )
    fits_words = word_count <= budget.max_words
    fits_pages = budget.max_pages is None or pages <= budget.max_pages
    fits_bytes = est_bytes <= budget.max_bytes
    return fits_words and fits_pages and fits_bytes


def _is_part_divider_span(span: _AtomicSpan) -> bool:
    """Return whether ``span`` is a 1-2 page major Part title sheet (e.g. ``Part A``)."""
    pages = span.end_page_exclusive - span.start_page
    norm_title = normalize_bookmark_title(span.title or "")
    return (
        1 <= pages <= PART_DIVIDER_MAX_PAGES
        and span.word_count <= PART_DIVIDER_MAX_WORDS
        and bool(_PART_DIVIDER_RE.match(norm_title))
    )


def _coalesce_part_dividers(
    spans: Sequence[_AtomicSpan],
    counter: _PageWordCounter,
) -> list[_AtomicSpan]:
    """Attach 1-2 page Part divider sheets to the chapter immediately following them.

    Args:
        spans: Ordered contiguous top-level atomic spans.
        counter: Cached page word counter.

    Returns:
        Coalesced spans with Part divider sheets merged forward.
    """
    if len(spans) <= 1:
        return list(spans)
    merged: list[_AtomicSpan] = []
    pending_start: int | None = None
    for idx, span in enumerate(spans):
        if idx + 1 < len(spans) and _is_part_divider_span(span):
            if pending_start is None:
                pending_start = span.start_page
            continue
        if pending_start is not None:
            merged.append(
                _AtomicSpan(
                    start_page=pending_start,
                    end_page_exclusive=span.end_page_exclusive,
                    word_count=counter.span_words(
                        pending_start, span.end_page_exclusive
                    ),
                    title=span.title,
                )
            )
            pending_start = None
        else:
            merged.append(span)
    if pending_start is not None:
        tail = spans[-1]
        merged.append(
            _AtomicSpan(
                start_page=pending_start,
                end_page_exclusive=tail.end_page_exclusive,
                word_count=counter.span_words(pending_start, tail.end_page_exclusive),
                title=tail.title,
            )
        )
    return merged


def _major_part_letter(title: str | None) -> str | None:
    """Extract leading Arm-style major Part letter (``A``..``K``) from a chapter title.

    Args:
        title: Optional bookmark title string.

    Returns:
        Single uppercase major Part letter, or ``None`` if absent.
    """
    if not title:
        return None
    match = _MAJOR_LETTER_RE.match(normalize_bookmark_title(title))
    return match.group(1) if match is not None else None


def _should_balance_split_here(
    *,
    group_start: int,
    group_end: int,
    cand_end: int,
    ch_end: int,
    rem_parts: int,
    budget: NotebookBudget,
    counter: _PageWordCounter,
    source_bytes: int,
) -> bool:
    """Decide whether flushing at ``group_end`` yields a more balanced chapter split.

    Returns:
        ``True`` if closing the current group improves page balance feasibly.
    """
    if rem_parts <= 1:
        return False
    ideal_pages = (ch_end - group_start) / rem_parts
    if abs((cand_end - group_start) - ideal_pages) <= abs(
        (group_end - group_start) - ideal_pages
    ):
        return False
    rem_slots = rem_parts - 1
    rem_pages = ch_end - group_end
    rem_words = counter.span_words(group_end, ch_end)
    fits_rem_pages = (
        budget.max_pages is None or rem_pages <= budget.max_pages * rem_slots
    )
    fits_rem_bytes = source_bytes <= 0 or rem_pages <= ch_end
    return (
        rem_words <= budget.max_words * rem_slots and fits_rem_pages and fits_rem_bytes
    )


def _pack_atomic_spans_balanced(
    *,
    spans: Sequence[_AtomicSpan],
    budget: NotebookBudget,
    counter: _PageWordCounter,
    source_bytes: int,
    total_pages: int,
) -> list[tuple[int, int, int]]:
    """Pack subdivided spans of one oversized chapter into balanced within-budget parts.

    Args:
        spans: Subdivided child spans belonging to one oversized chapter.
        budget: Active ``NotebookBudget`` configuration.
        counter: Cached page word counter.
        source_bytes: Byte size of the source PDF for density estimation.
        total_pages: Total number of pages in the source PDF.

    Returns:
        Balanced ``(start_page, end_page_exclusive, word_count)`` chapter groups.
    """
    if not spans:
        return []

    ch_start = spans[0].start_page
    ch_end = spans[-1].end_page_exclusive
    ch_pages = ch_end - ch_start
    ch_est_bytes = (
        int(source_bytes * (ch_pages / total_pages))
        if source_bytes > 0 and total_pages > 0
        else 0
    )
    target_parts = max(
        1,
        math.ceil(counter.span_words(ch_start, ch_end) / budget.max_words),
        math.ceil(ch_pages / budget.max_pages) if budget.max_pages is not None else 1,
        math.ceil(ch_est_bytes / budget.max_bytes),
    )

    groups: list[tuple[int, int, int]] = []
    group_start = spans[0].start_page
    group_end = spans[0].end_page_exclusive
    group_words = spans[0].word_count

    for span in spans[1:]:
        cand_end = span.end_page_exclusive
        cand_words = counter.span_words(group_start, cand_end)
        fits = _span_fits_budget(
            start_page=group_start,
            end_page_exclusive=cand_end,
            word_count=cand_words,
            budget=budget,
            source_bytes=source_bytes,
            total_pages=total_pages,
        )
        balance_split = fits and _should_balance_split_here(
            group_start=group_start,
            group_end=group_end,
            cand_end=cand_end,
            ch_end=ch_end,
            rem_parts=max(1, target_parts - len(groups)),
            budget=budget,
            counter=counter,
            source_bytes=source_bytes,
        )
        if fits and not balance_split:
            group_end = cand_end
            group_words = cand_words
        else:
            groups.append((group_start, group_end, group_words))
            group_start = span.start_page
            group_end = span.end_page_exclusive
            group_words = span.word_count

    groups.append((group_start, group_end, group_words))
    return groups


def _pack_top_level_spans(
    *,
    top_spans: Sequence[_AtomicSpan],
    entries: Sequence[BookmarkEntry],
    budget: NotebookBudget,
    counter: _PageWordCounter,
    source_bytes: int,
    total_pages: int,
) -> list[tuple[int, int, int]]:
    """Pack top-level chapters cleanly while isolating subdivided multi-part chapters.

    Args:
        top_spans: Contiguous top-level bookmark spans covering ``[0, total_pages)``.
        entries: Complete document bookmark entries.
        budget: Active ``NotebookBudget`` configuration.
        counter: Cached page word counter.
        source_bytes: Byte size of the source PDF for density estimation.
        total_pages: Total number of pages in the source PDF.

    Returns:
        Ordered ``(start_page, end_page_exclusive, word_count)`` candidate groups.
    """
    coalesced = _coalesce_part_dividers(top_spans, counter)
    if not coalesced:
        return []

    groups: list[tuple[int, int, int]] = []
    acc_start: int | None = None
    acc_end = 0
    acc_words = 0
    acc_letter: str | None = None
    major_part_split_floor = (
        budget.max_pages // 2 if budget.max_pages is not None else 250
    )

    for span in coalesced:
        span_fits = _span_fits_budget(
            start_page=span.start_page,
            end_page_exclusive=span.end_page_exclusive,
            word_count=span.word_count,
            budget=budget,
            source_bytes=source_bytes,
            total_pages=total_pages,
        )
        if not span_fits:
            if acc_start is not None:
                groups.append((acc_start, acc_end, acc_words))
                acc_start = None
                acc_letter = None
            sub_spans = _subdivide_span(
                span=span,
                entries=entries,
                budget=budget,
                counter=counter,
                min_child_depth=1,
            )
            groups.extend(
                _pack_atomic_spans_balanced(
                    spans=sub_spans,
                    budget=budget,
                    counter=counter,
                    source_bytes=source_bytes,
                    total_pages=total_pages,
                )
            )
            continue

        span_letter = _major_part_letter(span.title)
        if acc_start is None:
            acc_start = span.start_page
            acc_end = span.end_page_exclusive
            acc_words = span.word_count
            acc_letter = span_letter
            continue

        crossed_major_part = (
            acc_letter is not None
            and span_letter is not None
            and span_letter != acc_letter
            and (acc_end - acc_start) >= major_part_split_floor
        )
        cand_words = counter.span_words(acc_start, span.end_page_exclusive)
        cand_fits = _span_fits_budget(
            start_page=acc_start,
            end_page_exclusive=span.end_page_exclusive,
            word_count=cand_words,
            budget=budget,
            source_bytes=source_bytes,
            total_pages=total_pages,
        )
        if cand_fits and not crossed_major_part:
            acc_end = span.end_page_exclusive
            acc_words = cand_words
            if span_letter is not None:
                acc_letter = span_letter
        else:
            groups.append((acc_start, acc_end, acc_words))
            acc_start = span.start_page
            acc_end = span.end_page_exclusive
            acc_words = span.word_count
            acc_letter = span_letter

    if acc_start is not None:
        groups.append((acc_start, acc_end, acc_words))
    return groups


def _write_page_range_pdf(
    *,
    reader: PdfReader,
    entries: Sequence[BookmarkEntry],
    start_page: int,
    end_page_exclusive: int,
    out_path: Path,
    title: str,
    keep_annots: bool,
) -> tuple[int, tuple[str, ...]]:
    """Write ``[start_page, end_page_exclusive)`` with remapped outlines.

    Args:
        reader: Open source ``PdfReader``.
        entries: Complete source bookmark table.
        start_page: Zero-based inclusive start page.
        end_page_exclusive: Zero-based exclusive end page.
        out_path: Output PDF file path.
        title: Document ``/Title`` metadata string.
        keep_annots: Whether to preserve ``/Annots`` link dictionaries.

    Returns:
        Tuple of ``(size_bytes, top_bookmark_titles)``.
    """
    writer = PdfWriter()
    excluded: tuple[str, ...] | None = None if keep_annots else ("/Annots",)
    writer.append(
        reader,
        pages=(start_page, end_page_exclusive),
        import_outline=False,
        excluded_fields=excluded,
    )
    top_bookmarks = _add_span_outlines(
        writer=writer,
        entries=entries,
        start_page=start_page,
        end_page_exclusive=end_page_exclusive,
    )
    writer.add_metadata({
        "/Title": title,
        "/Subject": (
            f"Pages {start_page + 1}-{end_page_exclusive} for Gemini Notebook"
        ),
        "/Creator": f"pdf_notebook_splitter.py v{TOOL_VERSION} (pypdf {pypdf.__version__})",
    })
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as handle:
        _ = writer.write(handle)
    return out_path.stat().st_size, top_bookmarks


def _choose_midpoint_split(
    entries: Sequence[BookmarkEntry],
    start_page: int,
    end_page_exclusive: int,
) -> int:
    """Choose a bookmark boundary closest to midpoint, or exact midpoint.

    Args:
        entries: Source document bookmark entries.
        start_page: Zero-based inclusive start page.
        end_page_exclusive: Zero-based exclusive end page.

    Returns:
        Zero-based interior split page index.
    """
    ideal = (start_page + end_page_exclusive) // 2
    interior = [
        entry.start_page
        for entry in entries
        if start_page < entry.start_page < end_page_exclusive
    ]
    if not interior:
        return ideal
    return min(interior, key=lambda page: (abs(page - ideal), page))


@dataclass(slots=True)
class _EmitContext:
    """Mutable state used while writing and bisecting PDF parts."""

    reader: PdfReader
    entries: Sequence[BookmarkEntry]
    budget: NotebookBudget
    counter: _PageWordCounter
    out_dir: Path
    source_stem: str
    keep_annots: bool
    temp_seq: int = 0

    def next_temp_path(self) -> Path:
        """Allocate a unique temporary PDF path inside ``out_dir``.

        Returns:
            Temporary PDF path not colliding with final part names.
        """
        self.temp_seq += 1
        return self.out_dir / f".__tmp_{self.source_stem}_{self.temp_seq:04d}.pdf"


def _emit_part_with_bisection(
    ctx: _EmitContext,
    start_page: int,
    end_page_exclusive: int,
    word_count: int,
) -> list[_RawWrittenPart]:
    """Write ``[start_page, end_page_exclusive)`` and bisect if over ``max_bytes``.

    Args:
        ctx: Shared emission state and budget configuration.
        start_page: Zero-based inclusive start page.
        end_page_exclusive: Zero-based exclusive end page.
        word_count: Counted or estimated words in the page interval.

    Returns:
        One or more ``_RawWrittenPart`` entries strictly within ``max_bytes``.

    Raises:
        ValueError: If a single page alone exceeds ``budget.max_bytes``.
    """
    temp_path = ctx.next_temp_path()
    try:
        size_bytes, top_bookmarks = _write_page_range_pdf(
            reader=ctx.reader,
            entries=ctx.entries,
            start_page=start_page,
            end_page_exclusive=end_page_exclusive,
            out_path=temp_path,
            title=f"{ctx.source_stem} (pp. {start_page + 1}-{end_page_exclusive})",
            keep_annots=ctx.keep_annots,
        )
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    if size_bytes <= ctx.budget.max_bytes:
        has_text = ctx.counter.span_has_text(start_page, end_page_exclusive)
        return [
            _RawWrittenPart(
                temp_path=temp_path,
                start_page=start_page,
                end_page_exclusive=end_page_exclusive,
                word_count=word_count,
                size_bytes=size_bytes,
                has_extractable_text=has_text,
                top_bookmarks=top_bookmarks,
            )
        ]

    temp_path.unlink(missing_ok=True)
    if end_page_exclusive - start_page <= 1:
        raise ValueError(
            f"Single page {start_page + 1} ({size_bytes:,} bytes) exceeds "
            f"max_bytes={ctx.budget.max_bytes:,}."
        )

    split_page = _choose_midpoint_split(ctx.entries, start_page, end_page_exclusive)
    left_words = ctx.counter.span_words(start_page, split_page)
    right_words = ctx.counter.span_words(split_page, end_page_exclusive)
    return [
        *_emit_part_with_bisection(ctx, start_page, split_page, left_words),
        *_emit_part_with_bisection(ctx, split_page, end_page_exclusive, right_words),
    ]


def _sanitize_slug(raw: str, *, max_len: int = MAX_SECTION_SLUG_LENGTH) -> str:
    """Convert raw section text into a bounded ASCII ``[A-Za-z0-9_-]`` filename slug.

    Args:
        raw: Raw bookmark or prefix string to sanitize.
        max_len: Maximum character length of the returned slug.

    Returns:
        Sanitized ASCII slug suitable for cross-platform filenames.
    """
    cleaned = re.sub(r"[^A-Za-z0-9-]+", "_", raw)
    cleaned = re.sub(r"_*-_*", "-", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_-")
    if len(cleaned) <= max_len:
        return cleaned
    clipped = cleaned[:max_len].rstrip("_-")
    last_sep = clipped.rfind("_")
    return clipped[:last_sep].rstrip("_-") if last_sep >= max_len // 2 else clipped


def _split_code_and_title(title: str) -> tuple[str | None, str]:
    """Split a normalized bookmark title into an optional section code and body.

    Args:
        title: Raw or normalized bookmark title string.

    Returns:
        Tuple of ``(underscore_code_or_none, remaining_title_body)``.
    """
    norm = normalize_bookmark_title(title)
    match = _SECTION_CODE_RE.match(norm)
    if match is None:
        return None, norm
    return match.group(1).replace(".", "_"), match.group(2).strip()


def _extract_topic_keywords(
    titles: Sequence[str],
    *,
    max_words: int = 5,
) -> list[str]:
    """Extract deduplicated domain keywords from one or more bookmark titles.

    Args:
        titles: Sequence of bookmark titles to summarize.
        max_words: Maximum number of non-stopword tokens to retain.

    Returns:
        Ordered list of informative keyword tokens.
    """
    seen: set[str] = set()
    keywords: list[str] = []
    for title in titles:
        _, body = _split_code_and_title(title)
        for token in re.findall(r"[A-Za-z0-9]+", body):
            folded = token.casefold()
            if len(token) < 2 or folded in _SLUG_STOPWORDS or folded in seen:
                continue
            seen.add(folded)
            keywords.append(token)
            if len(keywords) >= max_words:
                return keywords
    return keywords


def _extract_leaf_symbol(entry: BookmarkEntry) -> str | None:
    """Extract an instruction mnemonic, register name, or pseudocode identifier.

    Args:
        entry: Leaf or depth-2 ``BookmarkEntry`` record.

    Returns:
        Sanitized mnemonic/register identifier, or section code fallback.
    """
    code, body = _split_code_and_title(entry.normalized_title)
    head = body.split(",", 1)[0].split("(", 1)[0].strip()
    first_token = head.split()[0] if head else ""
    first_alt = first_token.split("|", 1)[0].split("<", 1)[0].strip("._-")
    if "/" in first_alt:
        path_sym = _sanitize_slug(first_alt.replace("/", "_"), max_len=24)
        return path_sym or None
    if _MNEMONIC_HEAD_RE.match(first_alt):
        return _sanitize_slug(first_alt, max_len=20) or None
    return code


def _is_part_divider_entry(entry: BookmarkEntry) -> bool:
    """Return whether a depth-0 bookmark is a 1-2 page major Part title sheet."""
    pages = entry.end_page_exclusive - entry.start_page
    return 1 <= pages <= PART_DIVIDER_MAX_PAGES and bool(
        _PART_DIVIDER_RE.match(entry.normalized_title)
    )


def _slug_for_single_chapter(
    d0: BookmarkEntry,
    entries: Sequence[BookmarkEntry],
    start_page: int,
    end_page_exclusive: int,
) -> str:
    """Build a section slug when a chunk lies inside a single top-level chapter.

    Args:
        d0: Enclosing depth-0 chapter bookmark entry.
        entries: Complete document bookmark entries.
        start_page: Zero-based inclusive start page of the chunk.
        end_page_exclusive: Zero-based exclusive end page of the chunk.

    Returns:
        Sanitized section slug describing the enclosed chapter or symbol range.
    """
    d0_code, _ = _split_code_and_title(d0.normalized_title)
    d0_words = _extract_topic_keywords([d0.normalized_title], max_words=3)
    covers_full_d0 = (
        start_page <= d0.start_page and end_page_exclusive >= d0.end_page_exclusive
    )
    if covers_full_d0:
        parts = [*([d0_code] if d0_code else []), *d0_words]
        return _sanitize_slug("_".join(parts))

    d1_overlaps = [
        e
        for e in entries
        if e.depth == 1
        and e.start_page >= d0.start_page
        and e.start_page < end_page_exclusive
        and e.end_page_exclusive > start_page
    ]
    d2_in_span = [
        e
        for e in entries
        if e.depth == 2 and start_page <= e.start_page < end_page_exclusive
    ]

    d1_codes = [
        c
        for c in (_split_code_and_title(e.normalized_title)[0] for e in d1_overlaps)
        if c
    ]
    if len(d1_codes) >= 2 and d1_codes[0] != d1_codes[-1]:
        header = f"{d1_codes[0]}-{d1_codes[-1]}"
        topics = _extract_topic_keywords(
            [e.normalized_title for e in d1_overlaps], max_words=4
        )
        return _sanitize_slug("_".join([header, *(topics or d0_words)]))

    header = d1_codes[0] if len(d1_codes) == 1 else (d0_code or "")
    if d2_in_span:
        first_sym = _extract_leaf_symbol(d2_in_span[0])
        last_sym = _extract_leaf_symbol(d2_in_span[-1])
        if first_sym and last_sym:
            range_tag = (
                first_sym if first_sym == last_sym else f"{first_sym}_to_{last_sym}"
            )
            tokens = [*([header] if header else []), *d0_words[:2], range_tag]
            return _sanitize_slug("_".join(tokens))

    fallback_words = d0_words or _extract_topic_keywords(
        [e.normalized_title for e in d1_overlaps], max_words=3
    )
    tokens = [
        *([header] if header else []),
        *fallback_words,
        f"pp{start_page + 1}-{end_page_exclusive}",
    ]
    return _sanitize_slug("_".join(tokens))


def _build_part_section_slug(
    entries: Sequence[BookmarkEntry],
    start_page: int,
    end_page_exclusive: int,
) -> str:
    """Derive a concise, filesystem-safe section slug for ``[start_page, end_page_exclusive)``.

    Args:
        entries: Complete document bookmark entries.
        start_page: Zero-based inclusive start page of the chunk.
        end_page_exclusive: Zero-based exclusive end page of the chunk.

    Returns:
        Non-empty ASCII section slug summarizing the chapters or items in the chunk.
    """
    raw_d0 = [
        e
        for e in entries
        if e.depth == 0
        and 0 <= e.start_page < end_page_exclusive
        and e.end_page_exclusive > start_page
    ]
    non_dividers = [e for e in raw_d0 if not _is_part_divider_entry(e)]
    overlapping_d0 = non_dividers or raw_d0
    if not overlapping_d0:
        return f"pp{start_page + 1}_to_{end_page_exclusive}"

    if len(overlapping_d0) == 1:
        slug = _slug_for_single_chapter(
            overlapping_d0[0], entries, start_page, end_page_exclusive
        )
        return slug or f"pp{start_page + 1}_to_{end_page_exclusive}"

    codes: list[str] = []
    has_preface = False
    has_glossary = False
    chapter_entries: list[str] = []
    for entry in overlapping_d0:
        code, body = _split_code_and_title(entry.normalized_title)
        folded = body.casefold()
        if code is not None:
            codes.append(code)
            chapter_entries.append(entry.normalized_title)
        elif "preface" in folded or "contents" in folded:
            has_preface = True
        elif "glossary" in folded:
            has_glossary = True
        elif start_page > 0:
            chapter_entries.append(entry.normalized_title)

    prefix_parts: list[str] = []
    if has_preface:
        prefix_parts.append("Preface")
    if len(codes) >= 2:
        prefix_parts.append(f"{codes[0]}-{codes[-1]}")
    elif len(codes) == 1:
        prefix_parts.append(codes[0])

    topics = _extract_topic_keywords(
        chapter_entries or [e.normalized_title for e in overlapping_d0],
        max_words=4 if not has_glossary else 3,
    )
    if has_glossary:
        topics.append("Glossary")
    combined = _sanitize_slug("_".join([*prefix_parts, *topics]))
    return combined or f"pp{start_page + 1}_to_{end_page_exclusive}"


def _finalize_notebook_parts(
    *,
    raw_parts: Sequence[_RawWrittenPart],
    entries: Sequence[BookmarkEntry],
    out_dir: Path,
    source_path: Path,
    name_prefix: str | None = None,
    include_section_slug: bool = True,
) -> list[ChunkPartResult]:
    """Rename temporary parts to section-descriptive filenames and compute digests.

    Args:
        raw_parts: Unnumbered temporary parts emitted under budget.
        entries: Complete source bookmark table used to derive section slugs.
        out_dir: Destination directory for final part files.
        source_path: Original source PDF path.
        name_prefix: Optional filename stem prefix overriding ``source_path.stem``.
        include_section_slug: Append bookmark-derived section slugs to filenames.

    Returns:
        Ordered list of finalized ``ChunkPartResult`` records.
    """
    total_parts = len(raw_parts)
    pad = max(2, len(str(total_parts)))
    raw_prefix = (
        name_prefix.strip() if name_prefix and name_prefix.strip() else source_path.stem
    )
    stem = _sanitize_slug(raw_prefix, max_len=80) or "part"
    results: list[ChunkPartResult] = []

    for idx, raw in enumerate(raw_parts, start=1):
        slug = (
            _build_part_section_slug(entries, raw.start_page, raw.end_page_exclusive)
            if include_section_slug
            else ""
        )
        suffix = f"_{slug}" if slug else ""
        out_name = f"{stem}_part{idx:0{pad}d}_of_{total_parts:0{pad}d}{suffix}.pdf"
        final_path = out_dir / out_name
        _ = raw.temp_path.replace(final_path)
        sha256 = _compute_sha256(final_path)
        est_tokens = math.ceil(raw.word_count * TOKENS_PER_WORD_ESTIMATE)
        if not raw.has_extractable_text:
            sys.stderr.write(
                f"[WARN] {out_name} (pp. {raw.start_page + 1}-"
                f"{raw.end_page_exclusive}) contains no extractable text; "
                "Gemini Notebook requires an OCR text layer.\n"
            )
        results.append(
            ChunkPartResult(
                part_number=idx,
                total_parts=total_parts,
                output_name=out_name,
                source_pdf=source_path.name,
                source_start_page=raw.start_page + 1,
                source_end_page=raw.end_page_exclusive,
                page_count=raw.end_page_exclusive - raw.start_page,
                word_count=raw.word_count,
                estimated_tokens=est_tokens,
                size_bytes=raw.size_bytes,
                sha256=sha256,
                has_extractable_text=raw.has_extractable_text,
                top_bookmarks=raw.top_bookmarks,
            )
        )
    return results


def split_pdf_for_notebook(
    *,
    pdf_path: Path,
    out_dir: Path,
    budget: NotebookBudget | None = None,
    keep_annots: bool = False,
    name_prefix: str | None = None,
    include_section_slug: bool = True,
) -> list[ChunkPartResult]:
    """Split a large PDF into upload-ready parts under Gemini Notebook limits.

    Partitions the full page range ``[0, total_pages)`` along bookmark boundaries
    whenever possible, isolates and balances subdivided oversized chapters, falls
    back to balanced page splits for oversized leaf sections, and automatically
    bisects any rendered chunk exceeding ``budget.max_bytes``.

    Args:
        pdf_path: Path to the source PDF file.
        out_dir: Output directory where split PDF parts are written.
        budget: Optional ``NotebookBudget`` overriding safe defaults.
        keep_annots: Preserve source ``/Annots`` link dictionaries when writing.
        name_prefix: Optional filename prefix overriding ``pdf_path.stem``.
        include_section_slug: Append section-descriptive slugs to part filenames.

    Returns:
        Ordered list of ``ChunkPartResult`` records covering every source page.

    Raises:
        FileNotFoundError: If ``pdf_path`` does not exist.
        ValueError: If the PDF is encrypted, empty, or violates single-page caps.
    """
    if not pdf_path.is_file():
        raise FileNotFoundError(f"Input PDF not found: {pdf_path}")

    active_budget = budget if budget is not None else NotebookBudget()
    with _large_pdf_configuration():
        reader = PdfReader(str(pdf_path))
        if reader.is_encrypted:
            raise ValueError(
                f"PDF is encrypted ({pdf_path.name}); Gemini Notebook rejects "
                "password-protected PDFs."
            )

        total_pages = len(reader.pages)
        if total_pages == 0:
            raise ValueError(f"PDF has 0 pages: {pdf_path}")

        out_dir.mkdir(parents=True, exist_ok=True)
        entries = collect_bookmarks(reader)
        counter = _PageWordCounter(reader, active_budget.word_count_mode)
        top_spans = _build_contiguous_top_spans(entries, total_pages, counter)

        source_bytes = pdf_path.stat().st_size
        groups = _pack_top_level_spans(
            top_spans=top_spans,
            entries=entries,
            budget=active_budget,
            counter=counter,
            source_bytes=source_bytes,
            total_pages=total_pages,
        )

        emit_ctx = _EmitContext(
            reader=reader,
            entries=entries,
            budget=active_budget,
            counter=counter,
            out_dir=out_dir,
            source_stem=pdf_path.stem,
            keep_annots=keep_annots,
        )
        raw_parts: list[_RawWrittenPart] = []
        try:
            for start_p, end_p, group_words in groups:
                raw_parts.extend(
                    _emit_part_with_bisection(emit_ctx, start_p, end_p, group_words)
                )
            return _finalize_notebook_parts(
                raw_parts=raw_parts,
                entries=entries,
                out_dir=out_dir,
                source_path=pdf_path,
                name_prefix=name_prefix,
                include_section_slug=include_section_slug,
            )
        except Exception:
            for leftover in raw_parts:
                leftover.temp_path.unlink(missing_ok=True)
            raise


def write_notebook_manifest(
    *,
    manifest_path: Path,
    source_pdf: Path,
    source_total_pages: int,
    budget: NotebookBudget,
    parts: Sequence[ChunkPartResult],
) -> None:
    """Write machine-readable JSON manifest for Gemini Notebook split parts.

    Args:
        manifest_path: Destination JSON file path.
        source_pdf: Source PDF path used as input.
        source_total_pages: Total page count of the source PDF.
        budget: Configured ``NotebookBudget`` enforced during splitting.
        parts: Ordered sequence of emitted ``ChunkPartResult`` records.
    """
    payload: dict[str, object] = {
        "generated_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "tool_version": TOOL_VERSION,
        "pypdf_version": pypdf.__version__,
        "source_pdf": source_pdf.name,
        "source_total_pages": source_total_pages,
        "gemini_notebook_limits": {
            "hard_max_words_per_source": GEMINI_NOTEBOOK_HARD_MAX_WORDS,
            "hard_max_bytes_per_source": GEMINI_NOTEBOOK_HARD_MAX_BYTES,
            "free_tier_max_sources_per_notebook": GEMINI_NOTEBOOK_FREE_MAX_SOURCES,
        },
        "configured_budget": asdict(budget),
        "part_count": len(parts),
        "fits_free_tier_50_sources": len(parts) <= GEMINI_NOTEBOOK_FREE_MAX_SOURCES,
        "total_output_pages": sum(p.page_count for p in parts),
        "total_words": sum(p.word_count for p in parts),
        "total_size_bytes": sum(p.size_bytes for p in parts),
        "parts": [asdict(p) for p in parts],
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(payload, indent=2) + "\n",
        encoding="utf-8",
    )


def render_notebook_readme(
    *,
    source_pdf: Path,
    source_total_pages: int,
    budget: NotebookBudget,
    parts: Sequence[ChunkPartResult],
) -> str:
    """Render a GFM Markdown summary index for Gemini Notebook upload parts.

    Args:
        source_pdf: Source PDF path used as input.
        source_total_pages: Total page count of the source PDF.
        budget: Configured ``NotebookBudget`` enforced during splitting.
        parts: Ordered sequence of emitted ``ChunkPartResult`` records.

    Returns:
        Formatted GFM Markdown summary text.
    """
    total_mib = sum(p.size_bytes for p in parts) / BYTES_PER_MIB
    max_mib = budget.max_bytes / BYTES_PER_MIB
    total_words = sum(p.word_count for p in parts)
    free_ok = len(parts) <= GEMINI_NOTEBOOK_FREE_MAX_SOURCES
    lines: list[str] = [
        f"# Gemini Notebook Split Index: `{source_pdf.name}`",
        "",
        textwrap.fill(
            "Upload-ready PDF parts split below December 2026 Gemini Notebook "
            "(NotebookLM) per-source ceilings (`500,000` words and `200 MB`).",
            width=120,
            break_long_words=False,
            break_on_hyphens=False,
        ),
        "",
        f"- **Generated (UTC):** {datetime.datetime.now(datetime.UTC).date().isoformat()}",
        f"- **Source PDF:** `{source_pdf.name}` ({source_total_pages:,} pages)",
        f"- **Budget:** `<= {budget.max_words:,}` words, `<= {max_mib:.1f} MiB` (`mode={budget.word_count_mode}`)",
        f"- **Emitted Parts:** {len(parts)} ({total_words:,} words, {total_mib:.2f} MiB total)",
        f"- **Free Tier (<= 50 sources):** {'Yes' if free_ok else 'No (requires Plus/Pro/Ultra)'}",
        "",
        "## Generated Upload Parts",
        "",
        "| Part | File | Source Pages | Pages | Words | Est. Tokens | Size (MiB) | Text Layer |",
        "| ---: | :--- | :--- | ---: | ---: | ---: | ---: | :---: |",
    ]

    for part in parts:
        size_mib = part.size_bytes / BYTES_PER_MIB
        text_flag = "Yes" if part.has_extractable_text else "No"
        lines.append(
            f"| {part.part_number}/{part.total_parts} | `{part.output_name}` | "
            f"pp. {part.source_start_page}-{part.source_end_page} | "
            f"{part.page_count} | {part.word_count:,} | "
            f"{part.estimated_tokens:,} | {size_mib:.2f} | {text_flag} |"
        )

    lines.extend(["", "## Bookmark Highlights per Part", ""])
    for part in parts:
        summary = (
            "; ".join(part.top_bookmarks)
            if part.top_bookmarks
            else f"Pages {part.source_start_page}-{part.source_end_page}"
        )
        lines.extend([
            f"### Part {part.part_number}/{part.total_parts}: "
            f"`{part.output_name}` "
            f"(pp. {part.source_start_page}-{part.source_end_page})",
            "",
            textwrap.fill(
                textwrap.shorten(summary, width=240, placeholder="..."),
                width=120,
                break_long_words=False,
                break_on_hyphens=False,
            ),
            "",
        ])
    return "\n".join(lines)


def build_bundle(
    *,
    reader: PdfReader,
    entries: Sequence[BookmarkEntry],
    spec: SliceBundleSpec,
    out_path: Path,
    keep_annots: bool = False,
) -> BundleResult:
    """Slice all selected sections from ``reader`` into one bookmark-preserved PDF.

    Args:
        reader: Open ``PdfReader`` for the source manual.
        entries: Complete bookmark entries indexed from ``reader``.
        spec: Bundle specification listing target selectors and metadata.
        out_path: Destination file path for the generated PDF.
        keep_annots: Preserve source ``/Annots`` links instead of stripping them.

    Returns:
        ``BundleResult`` containing page totals, digest, and per-section spans.
    """
    with _large_pdf_configuration():
        matched = [resolve_selector(entries, sel) for sel in spec.selectors]
        writer = PdfWriter()
        excluded: tuple[str, ...] | None = None if keep_annots else ("/Annots",)

        section_records: list[ExtractedSectionRecord] = []
        output_offset = 0

        for sel, entry in zip(spec.selectors, matched, strict=True):
            writer.append(
                reader,
                pages=(entry.start_page, entry.end_page_exclusive),
                import_outline=False,
                excluded_fields=excluded,
            )
            _add_section_outline(
                writer=writer,
                entries=entries,
                root=entry,
                output_offset=output_offset,
            )
            span = entry.end_page_exclusive - entry.start_page
            section_records.append(
                ExtractedSectionRecord(
                    selector=f"{sel.kind}:{sel.pattern}",
                    matched_title=entry.title,
                    depth=entry.depth,
                    source_start_page=entry.start_page + 1,
                    source_end_page=entry.end_page_exclusive,
                    output_start_page=output_offset + 1,
                    output_end_page=output_offset + span,
                    page_count=span,
                )
            )
            output_offset += span

        writer.add_metadata({
            "/Title": spec.title,
            "/Subject": f"{spec.dr_module}: {spec.description}",
            "/Creator": f"pdf_notebook_splitter.py v{TOOL_VERSION} (pypdf {pypdf.__version__})",
        })

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("wb") as handle:
            _ = writer.write(handle)

    size_bytes = out_path.stat().st_size
    sha256 = _compute_sha256(out_path)
    return BundleResult(
        output_name=spec.output_name,
        dr_module=spec.dr_module,
        title=spec.title,
        description=spec.description,
        source_pdf=spec.source_pdf,
        source_total_pages=len(reader.pages),
        output_pages=output_offset,
        size_bytes=size_bytes,
        sha256=sha256,
        sections=tuple(section_records),
    )


def _require_str(mapping: Mapping[str, object], key: str, context: str) -> str:
    """Validate and extract a non-empty string field from a JSON object.

    Args:
        mapping: Decoded JSON object mapping.
        key: Required key name to look up.
        context: Diagnostic path prefix for error reporting.

    Returns:
        Validated non-empty string value.

    Raises:
        ValueError: If ``key`` is missing, non-string, or blank.
    """
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context}: expected non-empty string for key {key!r}.")
    return value


def _parse_selector_obj(raw_item: object, context: str) -> SectionSelector:
    """Parse one selector object from JSON configuration.

    Args:
        raw_item: Decoded JSON value representing one selector.
        context: Diagnostic path prefix for error reporting.

    Returns:
        Validated ``SectionSelector`` instance.

    Raises:
        ValueError: If the selector is malformed or uses an unknown kind.
    """
    if not isinstance(raw_item, Mapping):
        raise ValueError(f"{context}: selector must be a JSON object.")
    obj = cast("Mapping[str, object]", raw_item)
    kind = _require_str(obj, "kind", context)
    pattern = _require_str(obj, "pattern", context)
    if kind == "prefix":
        return SectionSelector(kind="prefix", pattern=pattern)
    if kind == "regex":
        return SectionSelector(kind="regex", pattern=pattern)
    raise ValueError(f"{context}: unsupported selector kind {kind!r}.")


def load_bundle_specs(config_path: Path) -> list[SliceBundleSpec]:
    """Load and validate batch slice bundle definitions from JSON.

    Args:
        config_path: Path to the JSON configuration file.

    Returns:
        List of validated ``SliceBundleSpec`` definitions.

    Raises:
        ValueError: If the configuration structure or any field is invalid.
    """
    raw_text = config_path.read_text(encoding="utf-8")
    loaded = cast("object", json.loads(raw_text))
    if not isinstance(loaded, Mapping):
        raise ValueError(f"{config_path}: root JSON value must be an object.")
    root = cast("Mapping[str, object]", loaded)
    raw_bundles = root.get("bundles")
    if not isinstance(raw_bundles, list) or not raw_bundles:
        raise ValueError(f"{config_path}: 'bundles' must be a non-empty JSON array.")

    specs: list[SliceBundleSpec] = []
    for idx, raw_bundle in enumerate(cast("list[object]", raw_bundles)):
        ctx = f"{config_path} bundles[{idx}]"
        if not isinstance(raw_bundle, Mapping):
            raise ValueError(f"{ctx}: bundle entry must be a JSON object.")
        bundle = cast("Mapping[str, object]", raw_bundle)
        raw_selectors = bundle.get("selectors")
        if not isinstance(raw_selectors, list) or not raw_selectors:
            raise ValueError(f"{ctx}: 'selectors' must be a non-empty JSON array.")
        selectors = tuple(
            _parse_selector_obj(item, f"{ctx}.selectors[{s_idx}]")
            for s_idx, item in enumerate(cast("list[object]", raw_selectors))
        )
        specs.append(
            SliceBundleSpec(
                output_name=_require_str(bundle, "output_name", ctx),
                source_pdf=_require_str(bundle, "source_pdf", ctx),
                dr_module=_require_str(bundle, "dr_module", ctx),
                title=_require_str(bundle, "title", ctx),
                description=_require_str(bundle, "description", ctx),
                selectors=selectors,
            )
        )
    return specs


def parse_cli_selectors(
    prefixes: Sequence[str],
    regexes: Sequence[str],
) -> tuple[SectionSelector, ...]:
    """Combine ``--prefix`` and ``--regex`` CLI flags into selectors.

    Args:
        prefixes: Prefix strings from ``--prefix``.
        regexes: Regular expression patterns from ``--regex``.

    Returns:
        Ordered tuple of ``SectionSelector`` values.
    """
    selectors = [SectionSelector(kind="prefix", pattern=p) for p in prefixes]
    selectors.extend(SectionSelector(kind="regex", pattern=r) for r in regexes)
    return tuple(selectors)


def run_batch(
    specs: Sequence[SliceBundleSpec],
    raw_dir: Path,
    out_dir: Path,
    *,
    keep_annots: bool = False,
) -> tuple[list[BundleResult], dict[str, int]]:
    """Execute batch extraction while caching open readers and bookmark indexes.

    Args:
        specs: Sequence of bundle definitions to build.
        raw_dir: Directory containing source PDFs.
        out_dir: Destination directory for sliced PDFs.
        keep_annots: Preserve source annotations when appending pages.

    Returns:
        Tuple of ``(results, source_page_counts)`` across all generated bundles.

    Raises:
        FileNotFoundError: If a referenced source PDF is missing from ``raw_dir``.
    """
    cache: dict[Path, tuple[PdfReader, list[BookmarkEntry]]] = {}
    source_page_counts: dict[str, int] = {}
    results: list[BundleResult] = []

    with _large_pdf_configuration():
        for spec in specs:
            src_path = (raw_dir / spec.source_pdf).resolve()
            if not src_path.is_file():
                raise FileNotFoundError(f"Source PDF not found: {src_path}")
            if src_path not in cache:
                reader = PdfReader(str(src_path))
                entries = collect_bookmarks(reader)
                cache[src_path] = (reader, entries)
                source_page_counts[spec.source_pdf] = len(reader.pages)

            reader, entries = cache[src_path]
            result = build_bundle(
                reader=reader,
                entries=entries,
                spec=spec,
                out_path=out_dir / spec.output_name,
                keep_annots=keep_annots,
            )
            results.append(result)
            size_mib = result.size_bytes / BYTES_PER_MIB
            print(
                f"[{result.dr_module}] {result.output_name}: "
                f"{result.output_pages} pp ({size_mib:.2f} MiB) <- {result.source_pdf}"
            )
    return results, source_page_counts


def write_manifest(manifest_path: Path, results: Sequence[BundleResult]) -> None:
    """Write machine-readable JSON manifest for all generated PDF bundles.

    Args:
        manifest_path: Destination JSON file path.
        results: Sequence of ``BundleResult`` records to serialize.
    """
    payload: dict[str, object] = {
        "generated_utc": datetime.datetime.now(datetime.UTC).isoformat(),
        "tool_version": TOOL_VERSION,
        "pypdf_version": pypdf.__version__,
        "bundle_count": len(results),
        "total_output_pages": sum(r.output_pages for r in results),
        "total_size_bytes": sum(r.size_bytes for r in results),
        "bundles": [asdict(r) for r in results],
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(payload, indent=2) + "\n",
        encoding="utf-8",
    )


def render_readme(
    results: Sequence[BundleResult],
    *,
    source_page_counts: Mapping[str, int],
) -> str:
    """Render a GFM Markdown index summarizing all sliced PDF bundles.

    Args:
        results: Completed bundle results from ``run_batch``.
        source_page_counts: Mapping of source PDF filename to total page count.

    Returns:
        Formatted Markdown index text.
    """
    total_pages = sum(r.output_pages for r in results)
    total_mib = sum(r.size_bytes for r in results) / BYTES_PER_MIB
    lines: list[str] = [
        "# Sliced PDF Reference Corpus",
        "",
        "Bookmark-matched, outline-preserving PDF slices extracted for Gemini Notebook and Deep Research workflows.",
        "",
        f"- **Generated (UTC):** {datetime.datetime.now(datetime.UTC).date().isoformat()}",
        f"- **Extractor:** `pdf_notebook_splitter.py` v{TOOL_VERSION} (`pypdf` {pypdf.__version__})",
        f"- **Bundles:** {len(results)} PDFs, {total_pages} pages total ({total_mib:.2f} MiB)",
        "",
        "## Extracted PDF Bundles",
        "",
        "| Module | Output PDF | Source Manual | Pages | Size (MiB) |",
        "| :--- | :--- | :--- | ---: | ---: |",
    ]

    for res in results:
        src_pages = source_page_counts.get(res.source_pdf, res.source_total_pages)
        size_mib = res.size_bytes / BYTES_PER_MIB
        lines.append(
            f"| {res.dr_module} | `{res.output_name}` | "
            f"`{res.source_pdf}` ({src_pages:,} pp) | "
            f"{res.output_pages} | {size_mib:.2f} |"
        )

    lines.extend(["", "## Included Sections per Bundle", ""])
    for res in results:
        lines.extend([
            f"### {res.dr_module}: `{res.output_name}` ({res.output_pages} pp)",
            "",
            textwrap.fill(
                res.description,
                width=120,
                break_long_words=False,
                break_on_hyphens=False,
            ),
            "",
            "| Extracted Bookmark | Source Pages | Output Pages | Count |",
            "| :--- | :--- | :--- | ---: |",
        ])
        lines.extend(
            f"| {sec.matched_title} | "
            f"pp. {sec.source_start_page}-{sec.source_end_page} | "
            f"pp. {sec.output_start_page}-{sec.output_end_page} | "
            f"{sec.page_count} |"
            for sec in res.sections
        )
        lines.append("")

    return "\n".join(lines)


def _add_inspection_and_slice_args(parser: argparse.ArgumentParser) -> None:
    """Register outline-inspection, single-slice, and batch-config flags."""
    parser.add_argument(
        "--pdf",
        type=Path,
        default=None,
        help="Input PDF path for --list-bookmarks, single-file, or notebook splitting.",
    )
    parser.add_argument(
        "--list-bookmarks",
        action="store_true",
        help="Print bookmark entries and page spans for --pdf.",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=None,
        help="Optional max outline depth (0-based) for --list-bookmarks.",
    )
    parser.add_argument(
        "--filter",
        type=str,
        default=None,
        help="Optional substring filter for --list-bookmarks.",
    )
    parser.add_argument(
        "--prefix",
        action="append",
        default=[],
        help="Bookmark title prefix selector (repeatable).",
    )
    parser.add_argument(
        "--regex",
        action="append",
        default=[],
        help="Bookmark title regex selector (repeatable).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output PDF path for single-file slicing.",
    )
    parser.add_argument(
        "--title",
        type=str,
        default=None,
        help="Optional PDF title metadata for single-file slicing.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="JSON batch specification file.",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=None,
        help="Directory holding raw source PDFs for --config batch mode.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --split-for-notebook or --config batch mode.",
    )


def _add_notebook_and_output_args(parser: argparse.ArgumentParser) -> None:
    """Register Gemini Notebook chunking and shared output metadata flags."""
    parser.add_argument(
        "--split-for-notebook",
        action="store_true",
        help="Auto-split --pdf into upload-ready chunks below Gemini Notebook limits.",
    )
    parser.add_argument(
        "--max-words",
        type=int,
        default=DEFAULT_SAFE_MAX_WORDS,
        help=(
            f"Max words per part (default {DEFAULT_SAFE_MAX_WORDS:,}; "
            f"hard ceiling {GEMINI_NOTEBOOK_HARD_MAX_WORDS:,})."
        ),
    )
    parser.add_argument(
        "--max-mib",
        type=float,
        default=DEFAULT_SAFE_MAX_BYTES / BYTES_PER_MIB,
        help="Max MiB per part (default 40.0; hard ceiling 200 MB).",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=None,
        help="Optional exact byte cap per part overriding --max-mib.",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=DEFAULT_SAFE_MAX_PAGES,
        help=f"Soft page guardrail per part (default {DEFAULT_SAFE_MAX_PAGES}; 0 disables).",
    )
    parser.add_argument(
        "--word-count-mode",
        choices=("exact", "sampled"),
        default="exact",
        help="Word counting mode for --split-for-notebook (default exact).",
    )
    parser.add_argument(
        "--name-prefix",
        type=str,
        default=None,
        help="Optional filename prefix overriding source PDF stem in --split-for-notebook.",
    )
    parser.add_argument(
        "--no-section-slugs",
        action="store_true",
        help="Omit bookmark-derived section slugs from --split-for-notebook filenames.",
    )
    parser.add_argument(
        "--manifest-out",
        type=Path,
        default=None,
        help="Optional JSON manifest output path.",
    )
    parser.add_argument(
        "--readme-out",
        type=Path,
        default=None,
        help="Optional Markdown README output path.",
    )
    parser.add_argument(
        "--keep-annots",
        action="store_true",
        help="Preserve /Annots link dictionaries (slower on huge manuals).",
    )


def _build_arg_parser() -> argparse.ArgumentParser:
    """Construct CLI argument parser for inspection, slicing, batch, and notebook modes.

    Returns:
        Configured ``argparse.ArgumentParser`` instance.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Split large PDFs under December 2026 Gemini Notebook limits or "
            "extract bookmark-matched slices."
        ),
    )
    _add_inspection_and_slice_args(parser)
    _add_notebook_and_output_args(parser)
    return parser


def _run_list_mode(args: argparse.Namespace) -> int:
    """Execute ``--list-bookmarks`` mode.

    Args:
        args: Parsed CLI namespace containing ``pdf``, ``max_depth``, and ``filter``.

    Returns:
        Process exit status code (0 on success).
    """
    pdf_path = cast("Path", args.pdf)
    with _large_pdf_configuration():
        reader = PdfReader(str(pdf_path))
        entries = collect_bookmarks(reader)
    filtered = filter_bookmarks(
        entries,
        max_depth=cast("int | None", args.max_depth),
        text_filter=cast("str | None", args.filter),
    )
    for entry in filtered:
        indent = "  " * entry.depth
        span = max(0, entry.end_page_exclusive - entry.start_page)
        print(
            f"{indent}[d={entry.depth}] p.{entry.start_page + 1}-"
            f"{entry.end_page_exclusive} ({span} pp): {entry.title}"
        )
    return 0


def _run_single_mode(args: argparse.Namespace) -> int:
    """Execute single-PDF ``--pdf --out`` slicing mode.

    Args:
        args: Parsed CLI namespace containing input PDF, selectors, and output path.

    Returns:
        Process exit status code (0 on success).

    Raises:
        ValueError: If neither ``--prefix`` nor ``--regex`` is supplied.
    """
    pdf_path = cast("Path", args.pdf)
    out_path = cast("Path", args.out)
    prefixes = cast("list[str]", args.prefix)
    regexes = cast("list[str]", args.regex)
    selectors = parse_cli_selectors(prefixes, regexes)
    if not selectors:
        raise ValueError("Provide at least one --prefix or --regex selector.")

    with _large_pdf_configuration():
        reader = PdfReader(str(pdf_path))
        entries = collect_bookmarks(reader)
        title = cast("str | None", args.title) or out_path.stem
        spec = SliceBundleSpec(
            output_name=out_path.name,
            source_pdf=pdf_path.name,
            dr_module="CUSTOM",
            title=title,
            description="Single-file bookmark slice",
            selectors=selectors,
        )
        result = build_bundle(
            reader=reader,
            entries=entries,
            spec=spec,
            out_path=out_path,
            keep_annots=bool(args.keep_annots),
        )
    size_mib = result.size_bytes / BYTES_PER_MIB
    print(f"Saved {result.output_pages} pp ({size_mib:.2f} MiB) -> {out_path}")
    return 0


def _run_notebook_split_mode(args: argparse.Namespace) -> int:
    """Execute ``--split-for-notebook`` chunking mode.

    Args:
        args: Parsed CLI namespace containing input PDF and budget parameters.

    Returns:
        Process exit status code (0 on success).

    Raises:
        ValueError: If ``--out-dir`` is missing or ``--max-mib`` is non-positive.
    """
    pdf_path = cast("Path", args.pdf)
    out_dir = cast("Path | None", args.out_dir)
    if out_dir is None:
        raise ValueError("--split-for-notebook requires --out-dir.")

    explicit_bytes = cast("int | None", args.max_bytes)
    if explicit_bytes is not None:
        max_bytes = explicit_bytes
    else:
        max_mib = cast("float", args.max_mib)
        if max_mib <= 0:
            raise ValueError(f"--max-mib must be positive; got {max_mib}.")
        max_bytes = int(max_mib * BYTES_PER_MIB)

    raw_max_pages = cast("int", args.max_pages)
    max_pages = None if raw_max_pages == 0 else raw_max_pages
    mode = cast("WordCountMode", args.word_count_mode)
    budget = NotebookBudget(
        max_words=cast("int", args.max_words),
        max_bytes=max_bytes,
        max_pages=max_pages,
        word_count_mode=mode,
    )

    parts = split_pdf_for_notebook(
        pdf_path=pdf_path,
        out_dir=out_dir,
        budget=budget,
        keep_annots=bool(args.keep_annots),
        name_prefix=cast("str | None", args.name_prefix),
        include_section_slug=not bool(args.no_section_slugs),
    )
    source_total_pages = sum(p.page_count for p in parts)

    manifest_out = cast("Path | None", args.manifest_out) or (out_dir / "manifest.json")
    write_notebook_manifest(
        manifest_path=manifest_out,
        source_pdf=pdf_path,
        source_total_pages=source_total_pages,
        budget=budget,
        parts=parts,
    )
    readme_out = cast("Path | None", args.readme_out) or (out_dir / "README.md")
    readme_text = render_notebook_readme(
        source_pdf=pdf_path,
        source_total_pages=source_total_pages,
        budget=budget,
        parts=parts,
    )
    readme_out.parent.mkdir(parents=True, exist_ok=True)
    readme_out.write_text(readme_text, encoding="utf-8")

    for part in parts:
        size_mib = part.size_bytes / BYTES_PER_MIB
        print(
            f"[Part {part.part_number}/{part.total_parts}] {part.output_name}: "
            f"pp. {part.source_start_page}-{part.source_end_page} "
            f"({part.page_count} pp, {part.word_count:,} words, {size_mib:.2f} MiB)"
        )
    return 0


def _run_batch_mode(args: argparse.Namespace) -> int:
    """Execute ``--config`` batch extraction mode.

    Args:
        args: Parsed CLI namespace with ``config``, ``raw_dir``, and ``out_dir``.

    Returns:
        Process exit status code (0 on success).

    Raises:
        ValueError: If ``--raw-dir`` or ``--out-dir`` is omitted.
    """
    config_path = cast("Path", args.config)
    raw_dir = cast("Path | None", args.raw_dir)
    out_dir = cast("Path | None", args.out_dir)
    if raw_dir is None or out_dir is None:
        raise ValueError("--config requires both --raw-dir and --out-dir.")

    specs = load_bundle_specs(config_path)
    results, page_counts = run_batch(
        specs,
        raw_dir,
        out_dir,
        keep_annots=bool(args.keep_annots),
    )
    manifest_out = cast("Path | None", args.manifest_out)
    if manifest_out is not None:
        write_manifest(manifest_out, results)
    readme_out = cast("Path | None", args.readme_out)
    if readme_out is not None:
        readme_text = render_readme(results, source_page_counts=page_counts)
        readme_out.parent.mkdir(parents=True, exist_ok=True)
        readme_out.write_text(readme_text, encoding="utf-8")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for inspecting, slicing, or chunking PDF documents.

    Args:
        argv: Optional argument list overriding ``sys.argv[1:]``.

    Returns:
        Process exit status code (0 on success).
    """
    parser = _build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.config is not None:
        return _run_batch_mode(args)
    if args.pdf is not None and args.split_for_notebook:
        return _run_notebook_split_mode(args)
    if args.pdf is not None and args.list_bookmarks:
        return _run_list_mode(args)
    if args.pdf is not None and args.out is not None:
        return _run_single_mode(args)

    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
