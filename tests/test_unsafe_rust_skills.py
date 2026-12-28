"""Integration, soundness, and provenance tests for the unsafe Rust skill suite."""

import hashlib
import json
import re
import tomllib
from typing import TYPE_CHECKING, Any

import pytest
import yaml

from scripts.ci.check_agentic_hygiene import (
    EVG003_TOOL_PIN_RE,
    GLOB_BRACE_RE,
    NEGATIVE_TRIGGER_RE,
    parse_frontmatter,
)
from tests.e2e.conftest import (
    ALLOWED_SKILL_SUBDIRECTORIES,
    MAX_FILE_BYTES,
    MIN_SKILL_DESCRIPTION_LENGTH,
    oracle_validate_rule,
    oracle_validate_skill,
)
from tests.test_plugin_integrity import REPO_ROOT


if TYPE_CHECKING:
    from pathlib import Path


AVOIDING_UNSAFE_DIR = REPO_ROOT / "skills" / "avoiding-unsafe-rust"
UNSAFE_REVIEW_DIR = REPO_ROOT / "skills" / "unsafe-rust-review"
RUST_PRO_DIR = REPO_ROOT / "skills" / "rust-pro"
GITHUB_FLOW_SKILL_MD = REPO_ROOT / "skills" / "github-flow-lifecycle" / "SKILL.md"
RUST_SAFETY_RULE_PATH = REPO_ROOT / "rules" / "rust-safety.md"
UNSAFE_VERIFIER_AGENT_PATH = REPO_ROOT / "agents" / "unsafe-rust-verifier.md"
NOTICE_PATH = REPO_ROOT / "NOTICE"
README_PATH = REPO_ROOT / "README.md"
PLUGIN_JSON_PATH = REPO_ROOT / "plugin.json"

UPSTREAM_COMMIT_SHA = "c6d134241b9ffa3137e17128b187d0080b03dffc"
UPSTREAM_README_SHA256 = (
    "96260ba17d579d6d0e14f6bcf1554c7451286fddaf35efbd62d41b9af0fce80f"
)
MAX_RUST_PRO_SKILL_BYTES = 23_500
MAX_RUST_SAFETY_RULE_BYTES = 3_000
MODIFICATION_NOTICE_SCAN_LINES = 45

EXPECTED_AVOIDING_UNSAFE_REFS: frozenset[str] = frozenset({
    "ffi-os-and-memory-layout.md",
    "std-concurrency-and-env.md",
})

EXPECTED_UNSAFE_REVIEW_NORMATIVE_REFS: frozenset[str] = frozenset({
    "conventions.md",
    "safety-doc-criteria.md",
    "comment-criteria-and-topics.md",
    "reject-patterns-and-deps.md",
    "references-and-hazards.md",
})

EXPECTED_UNSAFE_REVIEW_REFS: frozenset[str] = EXPECTED_UNSAFE_REVIEW_NORMATIVE_REFS | {
    "verification-and-tooling.md",
    "upstream-readme.md",
}

# Complete set of all 66 dotted [area.slug] rule IDs extracted from PR #1 baseline
# commit d3a51ae (skills/unsafe-rust-review/references/upstream-skill.md).
EXPECTED_UPSTREAM_RULE_IDS: frozenset[str] = frozenset({
    "auth.cite-contract",
    "auth.procedure",
    "auth.property-only",
    "axiom.std",
    "axiom.ub",
    "comment.contract",
    "comment.operation",
    "comment.premises",
    "comment.state-change",
    "comment.still-hold",
    "conv.anti-gullibility",
    "conv.comments",
    "conv.dedup",
    "conv.docs",
    "conv.field-invariant",
    "conv.format",
    "conv.nested-fn",
    "conv.safety-usable",
    "dep.caller-adversarial",
    "dep.hostile",
    "dep.sealed",
    "dep.selected",
    "dep.trait-laws",
    "dep.transitive",
    "doc.absent-impl",
    "doc.complete",
    "doc.folklore",
    "doc.hidden-obligations",
    "doc.no-strengthen",
    "doc.party",
    "doc.postconditions",
    "doc.ranges",
    "doc.semantic-vs-memory",
    "doc.temporal",
    "doc.validity-init-aliasing",
    "evidence.advisory",
    "evidence.axioms",
    "evidence.caller-code",
    "evidence.deps",
    "evidence.local",
    "evidence.project",
    "fact.classify",
    "hazard.edge-domain",
    "hazard.encapsulation",
    "hazard.lifetime-mut",
    "hazard.provenance",
    "hazard.safe-fn-wrap",
    "hazard.send-sync",
    "model.proof",
    "model.soundness",
    "model.theorem",
    "ref.creation",
    "ref.interior-mut",
    "ref.uninit",
    "rej.caller-guarantees",
    "rej.dep-vs-caller",
    "rej.miri-passes",
    "rej.no-panic",
    "rej.other-body",
    "rej.packed-ref",
    "rej.pointer-valid",
    "rej.trait-law",
    "rej.transmute-size",
    "rej.vec-owns",
    "rej.zero-len-null",
    "topics.func-ptr",
})

# All 11 top-level [area] section IDs from PR #1 baseline commit d3a51ae.
EXPECTED_UPSTREAM_AREA_IDS: frozenset[str] = frozenset({
    "auth",
    "axiom",
    "comment",
    "conv",
    "dep",
    "doc",
    "evidence",
    "hazard",
    "model",
    "rej",
    "topics",
})

# Minimum anchor IDs confirming each shard carries its assigned rule family.
EXPECTED_SHARD_ANCHOR_IDS: dict[str, tuple[str, ...]] = {
    "SKILL.md": ("model.theorem", "evidence.axioms", "fact.classify"),
    "references/conventions.md": (
        "conv.docs",
        "conv.anti-gullibility",
        "conv.dedup",
    ),
    "references/safety-doc-criteria.md": ("doc.party", "doc.absent-impl"),
    "references/comment-criteria-and-topics.md": (
        "comment.operation",
        "auth.procedure",
        "topics.func-ptr",
        "axiom.ub",
        "axiom.std",
    ),
    "references/reject-patterns-and-deps.md": (
        "rej.pointer-valid",
        "rej.miri-passes",
        "dep.selected",
        "dep.hostile",
    ),
    "references/references-and-hazards.md": (
        "ref.creation",
        "ref.uninit",
        "ref.interior-mut",
        "hazard.send-sync",
        "hazard.edge-domain",
    ),
}

FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})")
INLINE_CODE_SPAN_RE = re.compile(r"`[^`]*`")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
# Pandoc multiline table continuation rows start at column 0 with ':' + whitespace;
# GFM alignment separator rows like ':--- | :---' do NOT have whitespace after ':'.
PANDOC_TABLE_CONTINUATION_RE = re.compile(r"^:\s")
CUSTOM_ANCHOR_RE = re.compile(r"\{#[A-Za-z0-9_-]+\}")
APACHE_LICENSE_RE = re.compile(
    r"apache(?:-2\.0|\s+license,?\s+version\s+2\.0)", re.IGNORECASE
)
SEC_4B_RE = re.compile(r"(?:section|sec\.?)\s*4\(b\)", re.IGNORECASE)
MODIFICATION_WORD_RE = re.compile(r"\b(?:modif|adapt|deriv|shard)\w*", re.IGNORECASE)
UART_UNSAFE_NEW_RE = re.compile(
    r"\bpub\s+(?:const\s+)?unsafe\s+fn\s+new\s*\(\s*base_addr\s*:\s*usize\s*\)"
)
UART_SAFE_NEW_RE = re.compile(
    r"\bpub\s+(?:const\s+)?fn\s+new\s*\(\s*base_addr\s*:\s*usize\s*\)"
)


def _split_frontmatter(markdown_text: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter and stripped Markdown body.

    Args:
        markdown_text: Full UTF-8 contents of a Markdown file with frontmatter.

    Returns:
        Tuple of ``(frontmatter_dict, stripped_markdown_body)``.
    """
    assert markdown_text.startswith("---\n"), (
        "Document must begin with YAML frontmatter delimiter ---"
    )
    _, rest = markdown_text.split("---\n", 1)
    raw_yaml, body = rest.split("\n---\n", 1)
    parsed = yaml.safe_load(raw_yaml)
    assert isinstance(parsed, dict), "Frontmatter must parse to a YAML mapping"
    return parsed, body.lstrip("\n")


def _iter_non_fenced_lines(markdown_text: str) -> list[tuple[int, str]]:
    """Return ``(1-based line_number, line_text)`` outside frontmatter and code fences.

    Args:
        markdown_text: Full Markdown document text.

    Returns:
        List of visible prose/table lines outside YAML frontmatter and fenced blocks.
    """
    lines = markdown_text.splitlines()
    start_idx = 0
    if lines and lines[0] == "---":
        for idx in range(1, len(lines)):
            if lines[idx] == "---":
                start_idx = idx + 1
                break

    visible: list[tuple[int, str]] = []
    fence_char = ""
    fence_len = 0
    for idx in range(start_idx, len(lines)):
        line = lines[idx]
        match = FENCE_OPEN_RE.match(line)
        if not fence_char:
            if match is not None:
                marker = match.group(1)
                fence_char = marker[0]
                fence_len = len(marker)
                continue
            visible.append((idx + 1, line))
        elif match is not None:
            marker = match.group(1)
            if (
                marker[0] == fence_char
                and len(marker) >= fence_len
                and line.strip() == marker
            ):
                fence_char = ""
                fence_len = 0
    return visible


def _find_pandoc_or_anchor_defects(markdown_text: str) -> tuple[list[int], list[int]]:
    """Scan non-fenced Markdown lines for Pandoc ``:`` rows and raw ``{#...}`` anchors.

    Args:
        markdown_text: Full Markdown document text.

    Returns:
        Tuple of ``(pandoc_line_numbers, custom_anchor_line_numbers)``.
    """
    pandoc_lines: list[int] = []
    anchor_lines: list[int] = []
    for line_no, raw_line in _iter_non_fenced_lines(markdown_text):
        if PANDOC_TABLE_CONTINUATION_RE.match(raw_line):
            pandoc_lines.append(line_no)
        scrubbed = INLINE_CODE_SPAN_RE.sub("", raw_line)
        if CUSTOM_ANCHOR_RE.search(scrubbed):
            anchor_lines.append(line_no)
    return pandoc_lines, anchor_lines


def _iter_skill_markdown_files(skill_dir: Path) -> list[Path]:
    """Return all Markdown files under a skill directory in deterministic sorted order.

    Args:
        skill_dir: Path to the skill directory.

    Returns:
        Sorted list of ``*.md`` file paths.
    """
    return sorted(p for p in skill_dir.rglob("*.md") if p.is_file())


# ==============================================================================
# Unit Sanity Checks for Markdown Defect Detectors
# ==============================================================================


@pytest.mark.unit
def test_markdown_defect_detectors_flag_pandoc_and_anchors_but_allow_gfm() -> None:
    """Verify Pandoc ``: `` continuation and ``{#...}`` detectors ignore GFM alignment rows and code spans."""
    clean_gfm = (
        "# Clean Table\n\n"
        "Col A | Col B\n"
        ":--- | :---\n"
        "Val 1 | Val 2\n\n"
        "Documented `{#raw-anchor}` in inline code and:\n\n"
        "```markdown\n"
        ": inside fenced block\n"
        "### Heading {#inside-fence}\n"
        "```\n"
    )
    pandoc_lines, anchor_lines = _find_pandoc_or_anchor_defects(clean_gfm)
    assert pandoc_lines == []
    assert anchor_lines == []

    defective = (
        "| A | B |\n"
        "| --- | --- |\n"
        "| line 1 | text |\n"
        ": continuation : cell :\n\n"
        "### Heading {#custom-anchor}\n"
    )
    bad_pandoc, bad_anchors = _find_pandoc_or_anchor_defects(defective)
    assert bad_pandoc == [4]
    assert bad_anchors == [6]


# ==============================================================================
# Modular Sharding, File Layout, Byte Limits & Markdown Hygiene
# ==============================================================================


@pytest.mark.integration
def test_avoiding_unsafe_rust_sharding_layout_and_frontmatter() -> None:
    """Verify `skills/avoiding-unsafe-rust/` modular layout, frontmatter, and removal of `upstream-skill.md`."""
    assert AVOIDING_UNSAFE_DIR.is_dir(), "Missing skills/avoiding-unsafe-rust/"
    assert (AVOIDING_UNSAFE_DIR / "SKILL.md").is_file()
    assert (AVOIDING_UNSAFE_DIR / "UPSTREAM.md").is_file()

    subdirs = {p.name for p in AVOIDING_UNSAFE_DIR.iterdir() if p.is_dir()}
    assert subdirs <= ALLOWED_SKILL_SUBDIRECTORIES

    refs_dir = AVOIDING_UNSAFE_DIR / "references"
    assert refs_dir.is_dir(), "Missing skills/avoiding-unsafe-rust/references/"
    discovered_refs = {p.name for p in refs_dir.glob("*.md")}
    assert discovered_refs == EXPECTED_AVOIDING_UNSAFE_REFS
    assert not (refs_dir / "upstream-skill.md").exists(), (
        "Monolithic references/upstream-skill.md must be deleted after sharding"
    )

    assert oracle_validate_skill(AVOIDING_UNSAFE_DIR) == []
    fm, body = _split_frontmatter(
        (AVOIDING_UNSAFE_DIR / "SKILL.md").read_text(encoding="utf-8")
    )
    assert fm.get("name") == "avoiding-unsafe-rust"
    desc = str(fm.get("description", "")).strip()
    assert len(desc) >= MIN_SKILL_DESCRIPTION_LENGTH
    assert NEGATIVE_TRIGGER_RE.search(desc) is not None, (
        "avoiding-unsafe-rust description must include a negative trigger boundary"
    )
    metadata = fm.get("metadata")
    assert isinstance(metadata, dict)
    assert "version" in metadata
    assert "publisher" in metadata
    assert "/unsafe-rust-review" in body
    assert "/rust-pro" in body


@pytest.mark.integration
def test_unsafe_rust_review_sharding_layout_readme_hash_and_frontmatter() -> None:
    """Verify `skills/unsafe-rust-review/` shards, verbatim `upstream-readme.md` SHA-256, and frontmatter."""
    assert UNSAFE_REVIEW_DIR.is_dir(), "Missing skills/unsafe-rust-review/"
    assert (UNSAFE_REVIEW_DIR / "SKILL.md").is_file()
    assert (UNSAFE_REVIEW_DIR / "UPSTREAM.md").is_file()

    subdirs = {p.name for p in UNSAFE_REVIEW_DIR.iterdir() if p.is_dir()}
    assert subdirs <= ALLOWED_SKILL_SUBDIRECTORIES

    refs_dir = UNSAFE_REVIEW_DIR / "references"
    assert refs_dir.is_dir(), "Missing skills/unsafe-rust-review/references/"
    discovered_refs = {p.name for p in refs_dir.glob("*.md")}
    assert discovered_refs == EXPECTED_UNSAFE_REVIEW_REFS
    assert not (refs_dir / "upstream-skill.md").exists(), (
        "Monolithic references/upstream-skill.md must be deleted after sharding"
    )

    readme_path = refs_dir / "upstream-readme.md"
    actual_sha = hashlib.sha256(readme_path.read_bytes()).hexdigest()
    assert actual_sha == UPSTREAM_README_SHA256, (
        f"references/upstream-readme.md sha256 mismatch: {actual_sha} != {UPSTREAM_README_SHA256}"
    )

    assert oracle_validate_skill(UNSAFE_REVIEW_DIR) == []
    fm, body = _split_frontmatter(
        (UNSAFE_REVIEW_DIR / "SKILL.md").read_text(encoding="utf-8")
    )
    assert fm.get("name") == "unsafe-rust-review"
    desc = str(fm.get("description", "")).strip()
    assert len(desc) >= MIN_SKILL_DESCRIPTION_LENGTH
    assert NEGATIVE_TRIGGER_RE.search(desc) is not None, (
        "unsafe-rust-review description must include a negative trigger boundary"
    )
    metadata = fm.get("metadata")
    assert isinstance(metadata, dict)
    assert "version" in metadata
    assert "publisher" in metadata
    assert "/avoiding-unsafe-rust" in body
    assert "/rust-pro" in body


@pytest.mark.integration
def test_both_unsafe_rust_skills_byte_limits_links_and_gfm_hygiene() -> None:
    """Verify every `.md` file in both skills is < 24 KB with valid relative links and clean GFM."""
    checked_links = 0
    for skill_dir in (AVOIDING_UNSAFE_DIR, UNSAFE_REVIEW_DIR):
        md_files = _iter_skill_markdown_files(skill_dir)
        assert md_files, f"No Markdown files discovered under {skill_dir}"

        for md_file in md_files:
            rel_path = md_file.relative_to(REPO_ROOT)
            raw_bytes = md_file.read_bytes()
            assert 0 < len(raw_bytes) < MAX_FILE_BYTES, (
                f"{rel_path} raw size {len(raw_bytes)} B must be in (0, {MAX_FILE_BYTES})"
            )
            text = raw_bytes.decode("utf-8")
            if md_file.name == "SKILL.md":
                _, body = _split_frontmatter(text)
                body_bytes = len(body.encode("utf-8"))
                assert 0 < body_bytes < MAX_FILE_BYTES, (
                    f"{rel_path} body size {body_bytes} B must be in (0, {MAX_FILE_BYTES})"
                )

            pandoc_lines, anchor_lines = _find_pandoc_or_anchor_defects(text)
            assert not pandoc_lines, (
                f"Pandoc ':' continuation rows found in {rel_path} at lines {pandoc_lines}"
            )
            assert not anchor_lines, (
                f"Raw custom '{{#...}}' anchors found in {rel_path} at lines {anchor_lines}"
            )

            for line_no, raw_line in _iter_non_fenced_lines(text):
                scrubbed = INLINE_CODE_SPAN_RE.sub("", raw_line)
                for match in MARKDOWN_LINK_RE.finditer(scrubbed):
                    raw_target = match.group(1)
                    if raw_target.startswith(("http://", "https://", "mailto:", "#")):
                        continue
                    rel_target, _, _ = raw_target.partition("#")
                    if not rel_target:
                        continue
                    checked_links += 1
                    resolved = (md_file.parent / rel_target).resolve()
                    assert resolved.exists(), (
                        f"Broken relative Markdown link '{raw_target}' at {rel_path}:{line_no}"
                    )

    assert checked_links >= 10, (
        f"Expected at least 10 relative links across both skills, found {checked_links}"
    )


# ==============================================================================
# 100% Upstream [area.slug] Preservation & Phase B Segregation
# ==============================================================================


@pytest.mark.integration
def test_unsafe_rust_review_preserves_all_66_upstream_rule_ids_and_11_areas() -> None:
    """Verify 100% of upstream `[area.slug]` (66) and `[area]` (11) IDs survive sharding."""
    assert len(EXPECTED_UPSTREAM_RULE_IDS) == 66
    assert len(EXPECTED_UPSTREAM_AREA_IDS) == 11

    normative_paths = [
        UNSAFE_REVIEW_DIR / "SKILL.md",
        *(
            UNSAFE_REVIEW_DIR / "references" / name
            for name in sorted(EXPECTED_UNSAFE_REVIEW_NORMATIVE_REFS)
        ),
    ]
    combined_normative = "\n".join(
        p.read_text(encoding="utf-8") for p in normative_paths
    )

    missing_rule_ids = sorted(
        rule_id
        for rule_id in EXPECTED_UPSTREAM_RULE_IDS
        if f"[{rule_id}]" not in combined_normative
    )
    assert not missing_rule_ids, (
        f"Missing {len(missing_rule_ids)} upstream [area.slug] IDs: {missing_rule_ids}"
    )

    missing_area_ids = sorted(
        area_id
        for area_id in EXPECTED_UPSTREAM_AREA_IDS
        if f"[{area_id}]" not in combined_normative
    )
    assert not missing_area_ids, (
        f"Missing {len(missing_area_ids)} upstream [area] section IDs: {missing_area_ids}"
    )

    for rel_file, anchor_ids in EXPECTED_SHARD_ANCHOR_IDS.items():
        shard_text = (UNSAFE_REVIEW_DIR / rel_file).read_text(encoding="utf-8")
        for anchor_id in anchor_ids:
            assert f"[{anchor_id}]" in shard_text, (
                f"Expected [{anchor_id}] in skills/unsafe-rust-review/{rel_file}"
            )


@pytest.mark.integration
def test_unsafe_rust_review_core_axioms_and_phase_b_segregation() -> None:
    """Verify `[evidence.axioms]` and `[rej.miri-passes]` remain unweakened and Phase B is segregated."""
    skill_text = (UNSAFE_REVIEW_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "[evidence.axioms]" in skill_text
    assert "Rust Reference" in skill_text
    assert "standard library documentation" in skill_text

    rej_text = (
        UNSAFE_REVIEW_DIR / "references" / "reject-patterns-and-deps.md"
    ).read_text(encoding="utf-8")
    assert "[rej.miri-passes]" in rej_text
    assert "Miri" in rej_text
    assert "not axioms" in rej_text or "not replace a proof" in rej_text

    phase_b_path = UNSAFE_REVIEW_DIR / "references" / "verification-and-tooling.md"
    phase_b_text = phase_b_path.read_text(encoding="utf-8")
    assert "Phase B" in phase_b_text, (
        "verification-and-tooling.md must explicitly frame tooling as Phase B"
    )
    assert "[rej.miri-passes]" in phase_b_text, (
        "verification-and-tooling.md must cite [rej.miri-passes]"
    )
    assert "[evidence.axioms]" in phase_b_text, (
        "verification-and-tooling.md must cite [evidence.axioms]"
    )
    assert "-Zmiri-tree-borrows" in phase_b_text
    assert "-Zmiri-strict-provenance" in phase_b_text
    assert "cargo-careful" in phase_b_text
    assert "Kani" in phase_b_text or "kani" in phase_b_text
    assert "Verus" in phase_b_text or "verus" in phase_b_text
    assert "cargo-vet" in phase_b_text


@pytest.mark.integration
def test_avoiding_unsafe_rust_preserves_workflow_and_cited_modern_additions() -> None:
    """Verify `skills/avoiding-unsafe-rust/` preserves core sections and Rust 1.93-1.101 additions."""
    skill_text = (AVOIDING_UNSAFE_DIR / "SKILL.md").read_text(encoding="utf-8")
    ffi_text = (
        AVOIDING_UNSAFE_DIR / "references" / "ffi-os-and-memory-layout.md"
    ).read_text(encoding="utf-8")
    std_text = (
        AVOIDING_UNSAFE_DIR / "references" / "std-concurrency-and-env.md"
    ).read_text(encoding="utf-8")

    assert "./references/ffi-os-and-memory-layout.md" in skill_text
    assert "./references/std-concurrency-and-env.md" in skill_text
    assert "MaybeUninit" in ffi_text
    assert "zerocopy" in ffi_text
    assert "TransparentWrapper" in ffi_text
    assert "SyncView" in std_text
    assert "DropGuard" in std_text
    assert "Allocator" in std_text
    assert "conjure_zst" in std_text


# ==============================================================================
# Apache-2.0 Attribution & Section 4(b) Modification Notices
# ==============================================================================


@pytest.mark.integration
def test_apache_2_0_notice_and_upstream_manifests() -> None:
    """Verify `NOTICE` and both `UPSTREAM.md` manifests record exact upstream SHA, license, and credits."""
    notice_text = NOTICE_PATH.read_text(encoding="utf-8")
    avoid_upstream = (AVOIDING_UNSAFE_DIR / "UPSTREAM.md").read_text(encoding="utf-8")
    review_upstream = (UNSAFE_REVIEW_DIR / "UPSTREAM.md").read_text(encoding="utf-8")

    for label, text in (
        ("NOTICE", notice_text),
        ("skills/avoiding-unsafe-rust/UPSTREAM.md", avoid_upstream),
        ("skills/unsafe-rust-review/UPSTREAM.md", review_upstream),
    ):
        assert UPSTREAM_COMMIT_SHA in text, f"{label} missing pinned upstream SHA"
        assert APACHE_LICENSE_RE.search(text) is not None, (
            f"{label} missing Apache-2.0 license notice"
        )
        assert "Copyright 2026 Google LLC" in text, (
            f"{label} missing 'Copyright 2026 Google LLC'"
        )
        assert "google/rust-skills" in text, f"{label} missing google/rust-skills URL"

    for label, text in (
        ("NOTICE", notice_text),
        ("skills/unsafe-rust-review/UPSTREAM.md", review_upstream),
    ):
        assert "@joshlf" in text, f"{label} missing @joshlf attribution"
        assert "@manishearth" in text, f"{label} missing @manishearth attribution"

    for label, text in (
        ("NOTICE", notice_text),
        ("skills/avoiding-unsafe-rust/UPSTREAM.md", avoid_upstream),
    ):
        assert "Luca Versari" in text, f"{label} missing Luca Versari attribution"


@pytest.mark.integration
def test_apache_2_0_section_4b_modification_headers_on_all_modified_files() -> None:
    """Verify prominent Apache-2.0 Section 4(b) modification notices on all modified skill/reference files."""
    modified_files: list[Path] = [
        AVOIDING_UNSAFE_DIR / "SKILL.md",
        *(
            AVOIDING_UNSAFE_DIR / "references" / name
            for name in sorted(EXPECTED_AVOIDING_UNSAFE_REFS)
        ),
        UNSAFE_REVIEW_DIR / "SKILL.md",
        *(
            UNSAFE_REVIEW_DIR / "references" / name
            for name in sorted(EXPECTED_UNSAFE_REVIEW_REFS - {"upstream-readme.md"})
        ),
    ]

    for md_path in modified_files:
        rel_path = md_path.relative_to(REPO_ROOT)
        raw_text = md_path.read_text(encoding="utf-8")
        body = (
            _split_frontmatter(raw_text)[1] if md_path.name == "SKILL.md" else raw_text
        )
        header_window = "\n".join(body.splitlines()[:MODIFICATION_NOTICE_SCAN_LINES])

        assert APACHE_LICENSE_RE.search(header_window) is not None, (
            f"{rel_path} missing prominent Apache-2.0 reference in top header"
        )
        assert SEC_4B_RE.search(header_window) is not None, (
            f"{rel_path} missing prominent Section 4(b) / Sec. 4(b) notice in top header"
        )
        assert MODIFICATION_WORD_RE.search(header_window) is not None, (
            f"{rel_path} missing modification/adaptation statement in top header"
        )
        assert "google/rust-skills" in header_window or "Google LLC" in header_window, (
            f"{rel_path} missing google/rust-skills / Google LLC credit in top header"
        )


# ==============================================================================
# Decoupling from ada-spark-pro
# ==============================================================================


@pytest.mark.integration
def test_unsafe_rust_skills_decoupled_from_ada_spark_pro() -> None:
    """Assert zero references to `ada-spark-pro` anywhere under either unsafe Rust skill."""
    for skill_dir in (AVOIDING_UNSAFE_DIR, UNSAFE_REVIEW_DIR):
        for file_path in sorted(skill_dir.rglob("*")):
            if not file_path.is_file():
                continue
            text = file_path.read_text(encoding="utf-8")
            assert "ada-spark-pro" not in text.lower(), (
                f"Forbidden 'ada-spark-pro' reference found in {file_path.relative_to(REPO_ROOT)}"
            )


# ==============================================================================
# skills/rust-pro/ Two-Step Routing & 6 Defect Fixes
# ==============================================================================


@pytest.mark.integration
def test_rust_pro_skill_md_routing_budget_and_defects_1_2() -> None:
    """Verify `skills/rust-pro/SKILL.md` <= 23.5 KB, two-step routing, nightly `ptr::metadata`, and `pub unsafe fn inspect_packet_header`."""
    skill_md = RUST_PRO_DIR / "SKILL.md"
    raw_bytes = skill_md.read_bytes()
    assert len(raw_bytes) <= MAX_RUST_PRO_SKILL_BYTES, (
        f"skills/rust-pro/SKILL.md raw size {len(raw_bytes)} B exceeds {MAX_RUST_PRO_SKILL_BYTES} B"
    )

    text = raw_bytes.decode("utf-8")
    assert "/avoiding-unsafe-rust" in text
    assert "/unsafe-rust-review" in text
    assert "unsafe-rust-verifier" in text

    # Defect #1: core::ptr::metadata accurately documented as nightly (#81513).
    assert "core::ptr::metadata" in text
    assert "#81513" in text
    assert "nightly" in text.lower()

    # Defect #2: inspect_packet_header must be `pub unsafe fn` (never safe `pub fn`).
    assert "pub unsafe fn inspect_packet_header" in text
    assert "pub fn inspect_packet_header" not in text

    # Updated Miri invocation on nightly toolchain.
    assert "cargo +nightly miri test" in text


@pytest.mark.integration
def test_rust_pro_systems_manual_fixes_defects_3_4_5() -> None:
    """Verify `systems_paradigms_and_safety.md` fixes `Uart::new`, C-ABI `# Safety`, and invalid UBSan flag."""
    systems_path = RUST_PRO_DIR / "references" / "systems_paradigms_and_safety.md"
    raw_bytes = systems_path.read_bytes()
    assert len(raw_bytes) < MAX_FILE_BYTES
    text = raw_bytes.decode("utf-8")

    # Defect #3: Uart<Disabled>::new must be `pub [const] unsafe fn new(base_addr: usize)`.
    assert UART_UNSAFE_NEW_RE.search(text) is not None, (
        "Uart<Disabled>::new(base_addr: usize) must be declared `pub [const] unsafe fn`"
    )
    assert UART_SAFE_NEW_RE.search(text) is None, (
        "Uart<Disabled>::new(base_addr: usize) must not be a safe `pub [const] fn`"
    )
    assert "// Safety invariant:" in text

    # Defect #4: Hardened C-ABI # Safety contracts on Halos interceptor exports.
    assert 'pub unsafe extern "C" fn halos_interceptor_init' in text
    assert 'pub unsafe extern "C" fn halos_interceptor_process' in text
    c_abi_start = text.index("halos_interceptor_init")
    c_abi_end = text.find("impl Uart<Disabled>", c_abi_start)
    c_abi_block = text[c_abi_start:c_abi_end] if c_abi_end != -1 else text[c_abi_start:]
    assert "alias" in c_abi_block.lower(), (
        "C-ABI # Safety contract must specify non-aliasing obligations"
    )
    assert "SafetyState" in c_abi_block
    assert "core::ptr::write" in c_abi_block or "&raw mut" in c_abi_block

    # Defect #5: No invalid rustc `-Zsanitizer=undefined` flag anywhere in skills/rust-pro/.
    for md_path in _iter_skill_markdown_files(RUST_PRO_DIR):
        md_text = md_path.read_text(encoding="utf-8")
        rel_path = md_path.relative_to(REPO_ROOT)
        assert "-Zsanitizer=address,undefined" not in md_text, (
            f"Invalid -Zsanitizer=address,undefined found in {rel_path}"
        )
        assert "-Zsanitizer=undefined" not in md_text, (
            f"Invalid -Zsanitizer=undefined found in {rel_path}"
        )

    assert "/avoiding-unsafe-rust" in text
    assert "/unsafe-rust-review" in text
    assert "unsafe-rust-verifier" in text

    toolchain_text = (
        RUST_PRO_DIR / "references" / "toolchain_and_targets.md"
    ).read_text(encoding="utf-8")
    assert "#81513" in toolchain_text
    assert "nightly" in toolchain_text.lower()


@pytest.mark.integration
def test_rust_pro_examples_cargo_and_pixi_fix_defect_6() -> None:
    """Verify `examples/Cargo.toml` denies `unsafe_op_in_unsafe_fn` + `unsafe_code` and pins 1.99.1."""
    cargo_cfg = tomllib.loads(
        (RUST_PRO_DIR / "examples" / "Cargo.toml").read_text(encoding="utf-8")
    )
    assert cargo_cfg["package"]["rust-version"] == "1.99.1"

    rust_lints = cargo_cfg["lints"]["rust"]
    assert rust_lints.get("unsafe_code") == "deny"
    assert rust_lints.get("unsafe_op_in_unsafe_fn") == "deny"

    clippy_lints = cargo_cfg["lints"]["clippy"]
    assert clippy_lints.get("undocumented_unsafe_blocks") == "deny"
    assert clippy_lints.get("missing_safety_doc") == "deny"

    pixi_cfg = tomllib.loads(
        (RUST_PRO_DIR / "examples" / "pixi.toml").read_text(encoding="utf-8")
    )
    miri_task = pixi_cfg["tasks"]["test-miri"]
    miri_cmd = miri_task["cmd"] if isinstance(miri_task, dict) else str(miri_task)
    assert "+nightly" in miri_cmd
    assert "miri" in miri_cmd


# ==============================================================================
# Rule, Verifier Subagent & Catalog / Manifest Wiring
# ==============================================================================


@pytest.mark.integration
def test_rust_safety_glob_rule_contract() -> None:
    """Verify `rules/rust-safety.md` frontmatter, quoted globs, size <= 3 KB, EVG003, and routing."""
    assert RUST_SAFETY_RULE_PATH.is_file(), "Missing rules/rust-safety.md"
    raw_text = RUST_SAFETY_RULE_PATH.read_text(encoding="utf-8")
    assert len(raw_text.encode("utf-8")) <= MAX_RUST_SAFETY_RULE_BYTES, (
        f"rules/rust-safety.md exceeds {MAX_RUST_SAFETY_RULE_BYTES} bytes"
    )
    assert oracle_validate_rule(RUST_SAFETY_RULE_PATH, root=REPO_ROOT) == []
    assert EVG003_TOOL_PIN_RE.search(raw_text) is None, (
        "rules/rust-safety.md must be EVG003-clean without volatile tool pins"
    )

    fm, body = _split_frontmatter(raw_text)
    assert fm.get("trigger") == "glob"
    globs = fm.get("globs")
    assert isinstance(globs, str)
    assert "*.rs" in globs
    assert "Cargo.toml" in globs
    assert GLOB_BRACE_RE.search(globs) is None

    raw_globs = parse_frontmatter(raw_text).raw_values.get("globs", "")
    assert len(raw_globs) >= 2, (
        f"rules/rust-safety.md globs must be quoted, got {raw_globs!r}"
    )
    assert raw_globs[0] in {'"', "'"}, (
        f"rules/rust-safety.md globs must start with a quote, got {raw_globs!r}"
    )
    assert raw_globs[-1] == raw_globs[0], (
        f"rules/rust-safety.md globs must end with a matching quote, got {raw_globs!r}"
    )

    assert body.startswith("# ")
    assert "/avoiding-unsafe-rust" in body
    assert "/unsafe-rust-review" in body
    assert "unsafe-rust-verifier" in body
    assert "/rust-pro" in body


@pytest.mark.integration
def test_unsafe_rust_verifier_subagent_contract() -> None:
    """Verify `agents/unsafe-rust-verifier.md` read-only sandbox config and Phase A + Phase B workflow."""
    assert UNSAFE_VERIFIER_AGENT_PATH.is_file(), (
        "Missing agents/unsafe-rust-verifier.md"
    )
    raw_text = UNSAFE_VERIFIER_AGENT_PATH.read_text(encoding="utf-8")
    assert len(raw_text.encode("utf-8")) < MAX_FILE_BYTES

    fm, body = _split_frontmatter(raw_text)
    assert fm.get("name") == "unsafe-rust-verifier"
    assert fm.get("mainAgent") is False
    assert fm.get("subagent") is True
    assert fm.get("model") == "inherit"
    assert fm.get("commandExecutionPolicy") == "sandbox"
    assert fm.get("inheritMcp") is False
    assert fm.get("inheritCustomizations") is True

    tools = fm.get("tools")
    assert isinstance(tools, list)
    assert set(tools).isdisjoint({"write_file", "edit_file", "delete_file"})
    assert {"read_file", "run_command", "search_web", "send_message"} <= set(tools)

    assert body.startswith("# ")
    assert "Phase A" in body
    assert "Phase B" in body
    assert "/unsafe-rust-review" in body
    assert "/avoiding-unsafe-rust" in body
    assert "[evidence.axioms]" in body
    assert "[rej.miri-passes]" in body


@pytest.mark.integration
def test_plugin_manifest_readme_and_github_flow_catalog_wiring() -> None:
    """Verify `plugin.json`, `README.md`, and `skills/github-flow-lifecycle/SKILL.md` register the new suite."""
    manifest = json.loads(PLUGIN_JSON_PATH.read_text(encoding="utf-8"))
    keywords = set(manifest.get("keywords", []))
    assert "rust" in keywords, "plugin.json keywords missing 'rust'"
    assert "unsafe-rust" in keywords, "plugin.json keywords missing 'unsafe-rust'"
    assert "unsafe" in str(manifest.get("description", "")).lower()

    readme_text = README_PATH.read_text(encoding="utf-8")
    for expected_entry in (
        "avoiding-unsafe-rust",
        "unsafe-rust-review",
        "rust-safety.md",
        "unsafe-rust-verifier.md",
    ):
        assert expected_entry in readme_text, (
            f"README.md missing registration for '{expected_entry}'"
        )

    github_flow_raw = GITHUB_FLOW_SKILL_MD.read_bytes()
    assert len(github_flow_raw) < MAX_FILE_BYTES
    github_flow_text = github_flow_raw.decode("utf-8")
    assert "/avoiding-unsafe-rust" in github_flow_text
    assert "/unsafe-rust-review" in github_flow_text
