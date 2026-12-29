"""Integration, standards-citation, and proof-audit tests for the ada-spark-pro suite."""

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import ParseResult, urlparse

import pytest
import yaml

from scripts.validation.codes import ErrorCode
from tests.e2e.conftest import oracle_validate_rule
from tests.test_plugin_integrity import MAX_PLUGIN_SKILL_BODY_BYTES, REPO_ROOT


ADA_SPARK_PRO_DIR = REPO_ROOT / "skills" / "ada-spark-pro"
SKILL_MD_PATH = ADA_SPARK_PRO_DIR / "SKILL.md"
REFERENCES_DIR = ADA_SPARK_PRO_DIR / "references"
EXAMPLES_DIR = ADA_SPARK_PRO_DIR / "examples"
SCRIPTS_DIR = ADA_SPARK_PRO_DIR / "scripts"
AUDIT_SCRIPT_PATH = SCRIPTS_DIR / "audit_spark_proofs.py"
VERIFY_SCRIPT_PATH = SCRIPTS_DIR / "verify_spark_ada.sh"
SPARK_SAFETY_RULE_PATH = REPO_ROOT / "rules" / "spark-safety.md"
SPARK_VERIFIER_AGENT_PATH = REPO_ROOT / "agents" / "spark-proof-verifier.md"
LOCAL_CI_MATRIX_PATH = (
    REPO_ROOT / "skills" / "github-flow-lifecycle" / "references" / "local-ci-matrix.md"
)
ADA_PRO_TOOLCHAIN_REF_PATH = (
    REPO_ROOT
    / "skills"
    / "ada-pro"
    / "references"
    / "toolchain-sanitizers-testing-and-ci.md"
)

GNATFORMAT_SCAN_ROOTS = (
    REPO_ROOT / "skills",
    REPO_ROOT / "agents",
)
GNATFORMAT_SCAN_EXCLUDED_DIRS = frozenset({
    ".git",
    ".pixi",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "alire",
    "bin",
    "lib",
    "node_modules",
    "obj",
})
EXPECTED_GNATFORMAT_CHECK_FILES = frozenset({
    "agents/ada-idiom-verifier.md",
    "skills/ada-pro/SKILL.md",
    "skills/ada-pro/references/toolchain-sanitizers-testing-and-ci.md",
    "skills/ada-pro/scripts/verify_ada_pro.sh",
    "skills/ada-spark-pro/SKILL.md",
    "skills/github-flow-lifecycle/references/local-ci-matrix.md",
})

MAX_SKILL_DESCRIPTION_CHARS = 380
MAX_SKILL_STRIPPED_BODY_BYTES = 18_500
MAX_REFERENCE_LINES = 600
MAX_REFERENCE_BYTES = 36_000
MAX_SPARK_RULE_BYTES = 3_000
EM_DASH_CHAR = "\u2014"

EXPECTED_REFERENCE_SHARDS = {
    "standards-and-ada2022-subset.md",
    "contracts-ghost-and-proofs.md",
    "concurrency-mmio-and-c-abi.md",
    "toolchain-alire-and-ci.md",
}

LEGACY_REMOVED_PATHS = (
    REFERENCES_DIR / "canonical_patterns.md",
    REFERENCES_DIR / "toolchain_and_switches.md",
    EXAMPLES_DIR / "spark_project.gpr",
)

EXPECTED_EXAMPLE_FILES = (
    EXAMPLES_DIR / "alire.toml",
    EXAMPLES_DIR / "halos_spark_safety.gpr",
    EXAMPLES_DIR / "gnat.adc",
    EXAMPLES_DIR / "src" / "halos_safety_gate.ads",
    EXAMPLES_DIR / "src" / "halos_safety_gate.adb",
    EXAMPLES_DIR / "src" / "fsi_watchdog_mmio.ads",
    EXAMPLES_DIR / "src" / "fsi_watchdog_mmio.adb",
)

ACAA_HOSTNAMES = frozenset({"www.ada-auth.org", "ada-auth.org"})

REQUIRED_ACAA_HTTP_PATHS = (
    "/standards/ada22.html",
    "/standards/22rm_w_amd1/html/RM-TOC.html",
    "/standards/22aarm_w_amd1/html/AA-TOC.html",
    "/standards/overview22.html",
)

REQUIRED_ADACORE_HTTPS_PATH_PREFIXES = (
    "/spark2014-docs/html/lrm/",
    "/spark2014-docs/html/ug/",
)

REQUIRED_AUDIT_JSON_KEYS = {
    "project_dir",
    "artifacts_found",
    "sarif_path",
    "out_path",
    "unproved_checks",
    "unproved_count",
    "warnings_count",
    "prover_stats",
    "waivers",
    "undocumented_waivers_count",
    "ghost_symbols",
    "ghost_symbols_found",
    "passed",
}

FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})")
ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+#+\s*)?$")
INLINE_LINK_LABEL_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
INLINE_CODE_SPAN_RE = re.compile(r"`[^`]*`")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HTTP_URL_RE = re.compile(r"https?://[^\s()<>[\]\"'`]+")
TRAILING_CONTINUATION_BACKSLASH_RE = re.compile(r"(?<!\\)(?:\\\\)*\\\s*$")
GNATFORMAT_COMMAND_SEGMENT_RE = re.compile(
    r"(?<![\w-])gnatformat(?![\w-])(?P<args>(?:(?!(?<![\w-])gnatformat(?![\w-]))[^`|\n;&])*)"
)
GNATFORMAT_PROJECT_FLAG_RE = re.compile(
    r"(?<!\S)(?:-P(?:\S+|\s+\S+)|--project(?:=\S+|\s+\S+))"
)
GNATFORMAT_CHECK_FLAG_RE = re.compile(r"(?<!\S)--check(?![\w-])")
GNATFORMAT_NO_SUBPROJECTS_FLAG_RE = re.compile(r"(?<!\S)--no-subprojects(?![\w-])")
ALR_EXEC_GNATFORMAT_RE = re.compile(
    r"(?<![\w-])alr(?![\w-])"
    r"(?P<alr_args>(?:(?!(?<![\w-])alr(?![\w-]))[^`|\n;&])*?)"
    r"(?<!\S)exec(?:\s+--)?\s+(?:\S*/)?gnatformat(?![\w-])"
)
ALR_NON_INTERACTIVE_FLAG_RE = re.compile(r"(?<!\S)--non-interactive(?![\w-])")


@dataclass(slots=True, frozen=True, kw_only=True)
class _GnatformatProjectCheckFinding:
    """Single ``gnatformat`` project-scoped ``--check`` invocation found in text."""

    line_no: int
    command: str
    has_no_subprojects: bool


@dataclass(slots=True, frozen=True, kw_only=True)
class _AlrGnatformatExecFinding:
    """Single ``alr ... exec [--] gnatformat`` invocation found in text."""

    line_no: int
    command: str
    has_non_interactive: bool


def _iter_logical_lines(text: str) -> list[tuple[int, str]]:
    """Join shell-style trailing-backslash continuation lines with 1-based line numbers.

    Args:
        text: Raw UTF-8 document content.

    Returns:
        List of ``(start_line_number, joined_line_text)`` tuples.
    """
    raw_lines = text.splitlines()
    logical_lines: list[tuple[int, str]] = []
    idx = 0
    while idx < len(raw_lines):
        start_line = idx + 1
        parts = [raw_lines[idx]]
        while TRAILING_CONTINUATION_BACKSLASH_RE.search(
            parts[-1]
        ) is not None and idx + 1 < len(raw_lines):
            parts[-1] = parts[-1].rstrip()[:-1].rstrip()
            idx += 1
            parts.append(raw_lines[idx].lstrip())
        logical_lines.append((start_line, " ".join(parts)))
        idx += 1
    return logical_lines


def _find_gnatformat_project_checks(text: str) -> list[_GnatformatProjectCheckFinding]:
    """Find ``gnatformat`` command segments combining ``-P``/``--project`` and ``--check``.

    Handles either flag ordering and backslash-continued multi-line shell commands.

    Args:
        text: Raw UTF-8 document or script content.

    Returns:
        Ordered list of ``_GnatformatProjectCheckFinding`` entries.
    """
    findings: list[_GnatformatProjectCheckFinding] = []
    for line_no, logical_line in _iter_logical_lines(text):
        for match in GNATFORMAT_COMMAND_SEGMENT_RE.finditer(logical_line):
            args = match.group("args")
            if (
                GNATFORMAT_PROJECT_FLAG_RE.search(args) is None
                or GNATFORMAT_CHECK_FLAG_RE.search(args) is None
            ):
                continue
            findings.append(
                _GnatformatProjectCheckFinding(
                    line_no=line_no,
                    command=match.group(0).strip(),
                    has_no_subprojects=(
                        GNATFORMAT_NO_SUBPROJECTS_FLAG_RE.search(args) is not None
                    ),
                )
            )
    return findings


def _find_alr_gnatformat_execs(text: str) -> list[_AlrGnatformatExecFinding]:
    """Find ``alr ... exec [--] gnatformat`` invocations and track ``--non-interactive``.

    Args:
        text: Raw UTF-8 document or script content.

    Returns:
        Ordered list of ``_AlrGnatformatExecFinding`` entries.
    """
    findings: list[_AlrGnatformatExecFinding] = []
    for line_no, logical_line in _iter_logical_lines(text):
        for match in ALR_EXEC_GNATFORMAT_RE.finditer(logical_line):
            alr_args = match.group("alr_args")
            findings.append(
                _AlrGnatformatExecFinding(
                    line_no=line_no,
                    command=match.group(0).strip(),
                    has_non_interactive=(
                        ALR_NON_INTERACTIVE_FLAG_RE.search(alr_args) is not None
                    ),
                )
            )
    return findings


def _iter_skill_and_agent_text_files() -> list[Path]:
    """Return sorted candidate files under ``skills/`` and ``agents/`` skipping caches.

    Returns:
        Deterministic sorted list of regular files under ``skills/`` and ``agents/``.
    """
    candidates: list[Path] = []
    for scan_root in GNATFORMAT_SCAN_ROOTS:
        assert scan_root.is_dir(), (
            f"Missing required scan root: {scan_root.relative_to(REPO_ROOT)}"
        )
        for path in sorted(scan_root.rglob("*")):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(scan_root).parts
            if any(part in GNATFORMAT_SCAN_EXCLUDED_DIRS for part in rel_parts[:-1]):
                continue
            candidates.append(path)
    return candidates


def _extract_parsed_urls(text: str) -> list[ParseResult]:
    """Extract and parse ``http://`` / ``https://`` URLs from Markdown or source text.

    Args:
        text: Raw UTF-8 document content.

    Returns:
        Parsed ``urllib.parse.ParseResult`` entries with trailing punctuation trimmed.
    """
    return [
        urlparse(match.group(0).rstrip(".,;:")) for match in HTTP_URL_RE.finditer(text)
    ]


def _split_frontmatter(markdown_text: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter and Markdown body from a frontmatter document.

    Args:
        markdown_text: Raw UTF-8 text of the Markdown file.

    Returns:
        Tuple containing `(frontmatter_mapping, stripped_markdown_body)`.
    """
    assert markdown_text.startswith("---\n"), (
        "Markdown file must open with YAML frontmatter delimiter ---"
    )
    _, rest = markdown_text.split("---\n", 1)
    raw_yaml, body = rest.split("\n---\n", 1)
    parsed = yaml.safe_load(raw_yaml)
    assert isinstance(parsed, dict)
    return parsed, body.lstrip("\n")


def _iter_non_fenced_lines(markdown_text: str) -> list[tuple[int, str]]:
    """Return `(1-based line_number, line)` outside YAML frontmatter and code fences.

    Args:
        markdown_text: Full Markdown file contents.

    Returns:
        List of `(line_number, line_text)` pairs outside fenced code blocks.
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


def _gfm_heading_slug(heading_text: str) -> str:
    """Convert an ATX Markdown heading string into a GitHub Flavored Markdown slug.

    Args:
        heading_text: Raw heading text after `#` markers are stripped.

    Returns:
        Lowercase GFM heading slug without leading `#`.
    """
    cleaned = INLINE_LINK_LABEL_RE.sub(r"\1", heading_text)
    cleaned = cleaned.translate(str.maketrans("", "", "`*~")).strip().lower()
    cleaned = re.sub(r"[^\w\s-]", "", cleaned)
    return cleaned.replace(" ", "-")


def _collect_gfm_anchors(md_path: Path) -> set[str]:
    """Collect all GFM heading anchor slugs (including duplicate `-N` suffixes).

    Args:
        md_path: Path to a Markdown document.

    Returns:
        Set of valid GFM anchor identifiers in `md_path`.
    """
    text = md_path.read_text(encoding="utf-8")
    counts: dict[str, int] = {}
    anchors: set[str] = set()
    for _, line in _iter_non_fenced_lines(text):
        match = ATX_HEADING_RE.match(line)
        if match is None:
            continue
        base_slug = _gfm_heading_slug(match.group(2))
        if not base_slug:
            continue
        seen = counts.get(base_slug, 0)
        counts[base_slug] = seen + 1
        anchors.add(base_slug if seen == 0 else f"{base_slug}-{seen}")
    return anchors


def _alr_env_if_available() -> dict[str, str] | None:
    """Build an environment dict with `~/.local/bin` prepended when `alr` is installed.

    Returns:
        Environment dictionary containing `alr` on `PATH`, or `None` if unavailable.
    """
    local_bin = str(Path.home() / ".local" / "bin")
    current_path = os.environ.get("PATH", "")
    augmented_path = (
        f"{local_bin}{os.pathsep}{current_path}" if current_path else local_bin
    )
    if shutil.which("alr", path=augmented_path) is None:
        return None
    return {**os.environ, "PATH": augmented_path}


def _write_sarif(
    gnatprove_dir: Path,
    results: list[dict[str, Any]],
) -> None:
    """Write a synthetic GNATprove SARIF v2.1.0 report under `gnatprove_dir`.

    Args:
        gnatprove_dir: Target `<obj>/gnatprove` directory.
        results: List of SARIF result mappings.
    """
    gnatprove_dir.mkdir(parents=True, exist_ok=True)
    sarif_doc = {
        "$schema": "https://schemastore.azurewebsites.net/schemas/json/sarif-2.1.0-rtm.5.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "GNATprove",
                        "version": "16.2.0",
                    }
                },
                "results": results,
            }
        ],
    }
    (gnatprove_dir / "gnatprove.sarif").write_text(
        json.dumps(sarif_doc, indent=2),
        encoding="utf-8",
    )


@pytest.mark.integration
def test_ada_spark_pro_skill_frontmatter_and_context_budget() -> None:
    """Validate `skills/ada-spark-pro/SKILL.md` v2 metadata, description trim, H1, and <=18.5 KB body."""
    assert SKILL_MD_PATH.is_file(), "Missing skills/ada-spark-pro/SKILL.md"
    raw_text = SKILL_MD_PATH.read_text(encoding="utf-8")
    frontmatter, body = _split_frontmatter(raw_text)

    assert frontmatter.get("name") == "ada-spark-pro"
    description = str(frontmatter.get("description", "")).strip()
    assert 20 <= len(description) <= MAX_SKILL_DESCRIPTION_CHARS, (
        f"description is {len(description)} chars (must be <= {MAX_SKILL_DESCRIPTION_CHARS})"
    )
    assert "/gcp-spark" not in description

    metadata = frontmatter.get("metadata")
    assert isinstance(metadata, dict)
    assert metadata.get("version") == "v2"
    assert metadata.get("publisher") == "jamielapointe"

    body_lines = body.splitlines()
    assert body_lines, "SKILL.md body must not be empty"
    assert body_lines[0].startswith("# "), (
        "SKILL.md body must open with an H1 heading (# ...) for MD041"
    )

    body_bytes = len(body.encode("utf-8"))
    assert body_bytes <= MAX_SKILL_STRIPPED_BODY_BYTES, (
        f"skills/ada-spark-pro/SKILL.md body is {body_bytes} B (> {MAX_SKILL_STRIPPED_BODY_BYTES} B budget)"
    )
    assert body_bytes < MAX_PLUGIN_SKILL_BODY_BYTES


@pytest.mark.integration
def test_ada_spark_pro_zero_em_dashes_and_companion_customizations() -> None:
    """Verify 0 U+2014 em-dashes and clean budgets across skill docs, spark-safety rule, and verifier agent."""
    assert ADA_SPARK_PRO_DIR.is_dir(), "Missing skills/ada-spark-pro directory"
    assert SPARK_SAFETY_RULE_PATH.is_file(), "Missing rules/spark-safety.md"
    assert SPARK_VERIFIER_AGENT_PATH.is_file(), "Missing agents/spark-proof-verifier.md"

    rule_raw = SPARK_SAFETY_RULE_PATH.read_text(encoding="utf-8")
    assert len(rule_raw.encode("utf-8")) <= MAX_SPARK_RULE_BYTES
    _, rule_body = _split_frontmatter(rule_raw)
    assert rule_body.startswith("# ")

    _, agent_body = _split_frontmatter(
        SPARK_VERIFIER_AGENT_PATH.read_text(encoding="utf-8")
    )
    assert agent_body.startswith("# ")
    assert len(agent_body.encode("utf-8")) < MAX_PLUGIN_SKILL_BODY_BYTES

    md_targets = [
        *sorted(ADA_SPARK_PRO_DIR.rglob("*.md")),
        SPARK_SAFETY_RULE_PATH,
        SPARK_VERIFIER_AGENT_PATH,
    ]
    assert len(md_targets) >= 7

    for md_path in md_targets:
        content = md_path.read_text(encoding="utf-8")
        rel_path = md_path.relative_to(REPO_ROOT)
        assert EM_DASH_CHAR not in content, f"Forbidden U+2014 found in {rel_path}"
        assert "&mdash;" not in content, f"Forbidden &mdash; entity found in {rel_path}"
        assert "&#8212;" not in content, f"Forbidden &#8212; entity found in {rel_path}"
        assert "&#x2014;" not in content.lower(), (
            f"Forbidden &#x2014; entity found in {rel_path}"
        )

    forbidden_artifacts = {
        "alire",
        "alire.lock",
        "gnatprove.out",
        "gnatprove.sarif",
        "obj",
    }
    for entry in ADA_SPARK_PRO_DIR.rglob("*"):
        assert entry.name not in forbidden_artifacts, (
            f"Forbidden build artifact committed: {entry.relative_to(REPO_ROOT)}"
        )


@pytest.mark.integration
def test_ada_spark_pro_reference_shards_and_legacy_cleanup() -> None:
    """Validate exact 4 single-read reference shards (<=600L, <=36KB) and removal of legacy defective files."""
    discovered_refs = {p.name for p in REFERENCES_DIR.glob("*.md")}
    assert discovered_refs == EXPECTED_REFERENCE_SHARDS

    for shard_name in sorted(EXPECTED_REFERENCE_SHARDS):
        shard_path = REFERENCES_DIR / shard_name
        raw_text = shard_path.read_text(encoding="utf-8")
        line_count = len(raw_text.splitlines())
        byte_count = len(raw_text.encode("utf-8"))
        assert raw_text.startswith("# "), f"{shard_name} must start with an H1 heading"
        assert line_count <= MAX_REFERENCE_LINES, (
            f"{shard_name} has {line_count} lines (> {MAX_REFERENCE_LINES})"
        )
        assert byte_count <= MAX_REFERENCE_BYTES, (
            f"{shard_name} is {byte_count} bytes (> {MAX_REFERENCE_BYTES})"
        )

    for legacy_path in LEGACY_REMOVED_PATHS:
        assert not legacy_path.exists(), (
            f"Legacy path must be removed: {legacy_path.relative_to(REPO_ROOT)}"
        )


@pytest.mark.integration
def test_ada_spark_pro_markdown_links_and_heading_anchors_resolve() -> None:
    """Verify every relative link and `#heading-anchor` in `SKILL.md` and `references/*.md` resolves."""
    md_files = [SKILL_MD_PATH, *sorted(REFERENCES_DIR.glob("*.md"))]
    anchor_cache: dict[Path, set[str]] = {}
    checked_links = 0

    for md_file in md_files:
        assert md_file.is_file(), f"Missing Markdown file: {md_file}"
        text = md_file.read_text(encoding="utf-8")
        for line_no, raw_line in _iter_non_fenced_lines(text):
            scrubbed_line = INLINE_CODE_SPAN_RE.sub("", raw_line)
            for match in MARKDOWN_LINK_RE.finditer(scrubbed_line):
                raw_target = match.group(1)
                if raw_target.startswith(("http://", "https://", "mailto:")):
                    continue
                checked_links += 1
                rel_part, sep, fragment = raw_target.partition("#")
                target_path = (
                    md_file.resolve()
                    if not rel_part
                    else (md_file.parent / rel_part).resolve()
                )
                assert target_path.exists(), (
                    f"Broken relative link '{raw_target}' at "
                    f"{md_file.relative_to(REPO_ROOT)}:{line_no}"
                )
                if sep and fragment:
                    assert target_path.is_file(), (
                        f"Anchor fragment '#{fragment}' targets directory "
                        f"'{raw_target}' at {md_file.relative_to(REPO_ROOT)}:{line_no}"
                    )
                    assert target_path.suffix == ".md", (
                        f"Anchor fragment '#{fragment}' targets non-Markdown path "
                        f"'{raw_target}' at {md_file.relative_to(REPO_ROOT)}:{line_no}"
                    )
                    if target_path not in anchor_cache:
                        anchor_cache[target_path] = _collect_gfm_anchors(target_path)
                    valid_anchors = anchor_cache[target_path]
                    assert fragment in valid_anchors, (
                        f"Broken heading anchor '#{fragment}' in '{raw_target}' at "
                        f"{md_file.relative_to(REPO_ROOT)}:{line_no}; "
                        f"available={sorted(valid_anchors)}"
                    )

    assert checked_links >= 4


@pytest.mark.integration
def test_ada_spark_pro_normative_citations_and_http_acaa_guard() -> None:
    """Assert authoritative ACAA/AdaCore standards URLs and zero port-443 HTTPS ACAA links."""
    skill_docs = [SKILL_MD_PATH, *sorted(REFERENCES_DIR.glob("*.md"))]
    combined_corpus = "\n".join(p.read_text(encoding="utf-8") for p in skill_docs)
    parsed_urls = _extract_parsed_urls(combined_corpus)

    acaa_http_paths = {
        parsed.path
        for parsed in parsed_urls
        if parsed.scheme == "http" and parsed.hostname == "www.ada-auth.org"
    }
    for expected_path in REQUIRED_ACAA_HTTP_PATHS:
        assert expected_path in acaa_http_paths, (
            f"Missing required port-80 ACAA standards URL path: {expected_path}"
        )

    adacore_https_paths = [
        parsed.path
        for parsed in parsed_urls
        if parsed.scheme == "https" and parsed.hostname == "docs.adacore.com"
    ]
    for expected_prefix in REQUIRED_ADACORE_HTTPS_PATH_PREFIXES:
        assert any(path.startswith(expected_prefix) for path in adacore_https_paths), (
            f"Missing required AdaCore SPARK docs URL prefix: {expected_prefix}"
        )

    audited_files = [
        *(p for p in sorted(ADA_SPARK_PRO_DIR.rglob("*")) if p.is_file()),
        SPARK_SAFETY_RULE_PATH,
        SPARK_VERIFIER_AGENT_PATH,
    ]
    for path in audited_files:
        rel_path = path.relative_to(REPO_ROOT)
        for parsed_url in _extract_parsed_urls(path.read_text(encoding="utf-8")):
            assert not (
                parsed_url.scheme == "https" and parsed_url.hostname in ACAA_HOSTNAMES
            ), (
                f"Port-443 HTTPS ACAA timeout URL '{parsed_url.geturl()}' found in "
                f"{rel_path}; use port-80 http://"
            )


@pytest.mark.integration
def test_ada_spark_pro_examples_crate_and_scripts_layout() -> None:
    """Validate `examples/alire.toml`, Gold-provable Ada sources, and executable helper scripts."""
    for expected_file in EXPECTED_EXAMPLE_FILES:
        assert expected_file.is_file(), (
            f"Missing expected example file: {expected_file.relative_to(REPO_ROOT)}"
        )
        assert expected_file.stat().st_size > 0

    raw_alire_toml = (EXAMPLES_DIR / "alire.toml").read_text(encoding="utf-8")
    parsed_alire = tomllib.loads(raw_alire_toml)
    assert parsed_alire.get("name") == "halos_spark_safety"
    assert parsed_alire.get("project-files") == ["halos_spark_safety.gpr"]

    gpr_externals = parsed_alire.get("gpr-set-externals")
    assert isinstance(gpr_externals, dict)
    assert gpr_externals.get("SPARKLIB_MODE") == "light"

    depends_on = parsed_alire.get("depends-on")
    assert isinstance(depends_on, list)
    merged_deps: dict[str, Any] = {}
    for entry in depends_on:
        if isinstance(entry, dict):
            merged_deps.update(entry)
    assert merged_deps.get("gnat") == ">=16.1"
    assert merged_deps.get("gnatprove") == ">=16.2.0"
    assert "gnat-16.1.0-1+" in raw_alire_toml
    assert "gnat-16.2.0-pre0+" in raw_alire_toml
    assert "gnatprove-16.2.0-1+" in raw_alire_toml
    assert "glibc < 2.38" in raw_alire_toml

    assert AUDIT_SCRIPT_PATH.is_file()
    assert os.access(AUDIT_SCRIPT_PATH, os.X_OK), (
        "audit_spark_proofs.py must be +x executable"
    )
    assert VERIFY_SCRIPT_PATH.is_file()
    assert os.access(VERIFY_SCRIPT_PATH, os.X_OK), (
        "verify_spark_ada.sh must be +x executable"
    )
    syntax_check = subprocess.run(
        ["bash", "-n", str(VERIFY_SCRIPT_PATH)],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert syntax_check.returncode == 0, (
        f"bash -n failed on verify_spark_ada.sh: {syntax_check.stderr}"
    )


@pytest.mark.unit
def test_oracle_validate_rule_supports_glob_rule_and_rejects_bad_triggers(
    tmp_path: Path,
) -> None:
    """Verify `oracle_validate_rule` accepts `rules/spark-safety.md` (`trigger: glob`) and flags RUL002/RUL003."""
    assert oracle_validate_rule(SPARK_SAFETY_RULE_PATH, root=REPO_ROOT) == []
    assert oracle_validate_rule(REPO_ROOT / "rules" / "AGENTS.md", root=REPO_ROOT) == []

    missing_trigger = tmp_path / "missing-trigger.md"
    missing_trigger.write_text(
        "---\ndescription: Missing trigger field\n---\n\n# Scoped Rule\n",
        encoding="utf-8",
    )
    assert any(
        issue.code == ErrorCode.RUL003
        for issue in oracle_validate_rule(missing_trigger)
    )

    invalid_trigger = tmp_path / "invalid-trigger.md"
    invalid_trigger.write_text(
        "---\ntrigger: invalid_mode\n---\n\n# Scoped Rule\n",
        encoding="utf-8",
    )
    assert any(
        issue.code == ErrorCode.RUL003
        for issue in oracle_validate_rule(invalid_trigger)
    )

    standalone_fm = tmp_path / "AGENTS.md"
    standalone_fm.write_text(
        "---\ntrigger: always_on\n---\n\n# Forbidden Frontmatter\n",
        encoding="utf-8",
    )
    assert any(
        issue.code == ErrorCode.RUL002 for issue in oracle_validate_rule(standalone_fm)
    )


@pytest.mark.unit
def test_audit_spark_proofs_clean_sarif_and_justified_waivers(tmp_path: Path) -> None:
    """Verify clean SARIF + justified 4-arg `pragma Annotate` + `'Valid`-guarded `Potentially_Invalid` passes `--strict`."""
    assert AUDIT_SCRIPT_PATH.is_file(), "Missing audit_spark_proofs.py"
    gnatprove_dir = tmp_path / "obj" / "gnatprove"
    _write_sarif(gnatprove_dir, results=[])
    (gnatprove_dir / "gnatprove.out").write_text(
        'gate.adb:14:10: info: initialization of "Out_Torque" proved\n'
        "gate.adb:22:16: info: range check proved (CVC5: 2 VCs in max 0.02 seconds and 64 steps)\n"
        "gate.adb:26:14: info: postcondition proved (Trivial: 1 VC in max 0.00 seconds and 0 steps)\n",
        encoding="utf-8",
    )

    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "gate.ads").write_text(
        "pragma Ada_2022;\n"
        "with Interfaces.C;\n"
        "package Gate with SPARK_Mode => On is\n"
        "   procedure Validate (Raw : Interfaces.C.C_float; Ok : out Boolean)\n"
        "     with Potentially_Invalid => Raw;\n"
        "end Gate;\n",
        encoding="utf-8",
    )
    (src_dir / "gate.adb").write_text(
        "pragma Ada_2022;\n"
        "package body Gate with SPARK_Mode => On is\n"
        "   procedure Validate (Raw : Interfaces.C.C_float; Ok : out Boolean) is\n"
        "   begin\n"
        "      -- Hardware MMIO latch read validated against FSI TRM 4.2.\n"
        '      pragma Annotate (GNATprove, False_Positive, "volatile check", "Hardware MMIO");\n'
        "      Ok := Raw'Valid;\n"
        "   end Validate;\n"
        "end Gate;\n",
        encoding="utf-8",
    )

    proc = subprocess.run(
        [
            sys.executable,
            str(AUDIT_SCRIPT_PATH),
            "--project-dir",
            str(tmp_path),
            "--format",
            "json",
            "--strict",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, (
        f"Expected exit 0, got {proc.returncode}: {proc.stderr}\n{proc.stdout}"
    )
    payload = json.loads(proc.stdout)
    assert set(payload) >= REQUIRED_AUDIT_JSON_KEYS
    assert payload["artifacts_found"] is True
    assert payload["passed"] is True
    assert payload["unproved_count"] == 0
    assert payload["undocumented_waivers_count"] == 0

    prover_stats = payload["prover_stats"]
    assert isinstance(prover_stats, dict)
    assert bool(prover_stats)
    assert sum(int(v) for v in prover_stats.values()) >= 1

    waiver_kinds = {entry["kind"] for entry in payload["waivers"]}
    assert "Pragma_Annotate" in waiver_kinds
    assert "Potentially_Invalid" in waiver_kinds
    assert all(entry["justified"] is True for entry in payload["waivers"])


@pytest.mark.unit
def test_audit_spark_proofs_unproved_vc_json_and_markdown(tmp_path: Path) -> None:
    """Verify unproved VC in SARIF/`gnatprove.out` fails `--strict` with file/line/message and renders compact Markdown."""
    assert AUDIT_SCRIPT_PATH.is_file(), "Missing audit_spark_proofs.py"
    gnatprove_dir = tmp_path / "obj" / "gnatprove"
    _write_sarif(
        gnatprove_dir,
        results=[
            {
                "ruleId": "VC_OVERFLOW_CHECK",
                "kind": "fail",
                "level": "error",
                "message": {
                    "text": "medium: overflow check might fail (e.g. when X = 2147483647)"
                },
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": "src/faulty.adb"},
                            "region": {"startLine": 19, "startColumn": 18},
                        }
                    }
                ],
                "properties": {"counterexample": {"X": "2147483647"}},
            }
        ],
    )
    (gnatprove_dir / "gnatprove.out").write_text(
        "faulty.adb:19:18: medium: overflow check might fail (e.g. when X = 2147483647)\n",
        encoding="utf-8",
    )

    json_proc = subprocess.run(
        [
            sys.executable,
            str(AUDIT_SCRIPT_PATH),
            "--project-dir",
            str(tmp_path),
            "--format",
            "json",
            "--strict",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert json_proc.returncode == 1
    payload = json.loads(json_proc.stdout)
    assert payload["passed"] is False
    assert payload["unproved_count"] >= 1
    assert any(
        "faulty.adb" in str(item.get("file", ""))
        and item.get("line") == 19
        and "overflow check might fail" in str(item.get("message", ""))
        for item in payload["unproved_checks"]
    )

    md_proc = subprocess.run(
        [
            sys.executable,
            str(AUDIT_SCRIPT_PATH),
            "--project-dir",
            str(tmp_path),
            "--format",
            "markdown",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert "faulty.adb" in md_proc.stdout
    assert "overflow check might fail" in md_proc.stdout
    assert len(md_proc.stdout.splitlines()) <= 80


@pytest.mark.unit
def test_audit_spark_proofs_undocumented_waivers_fail_strict(tmp_path: Path) -> None:
    """Verify undocumented `pragma Assume` or `SPARK_Mode => Off` without justification fails `--strict`."""
    assert AUDIT_SCRIPT_PATH.is_file(), "Missing audit_spark_proofs.py"
    gnatprove_dir = tmp_path / "obj" / "gnatprove"
    _write_sarif(gnatprove_dir, results=[])
    (gnatprove_dir / "gnatprove.out").write_text(
        "waiver_leak.adb:6:14: info: assertion proved (CVC5: 1 VC in max 0.01 seconds and 10 steps)\n",
        encoding="utf-8",
    )

    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "waiver_leak.adb").write_text(
        "pragma Ada_2022;\n"
        "procedure Waiver_Leak (X : in out Integer) with SPARK_Mode => Off is\n"
        "begin\n"
        "\n"
        "\n"
        "\n"
        "   pragma Assume (X > 0);\n"
        "   X := X + 1;\n"
        "end Waiver_Leak;\n",
        encoding="utf-8",
    )

    proc = subprocess.run(
        [
            sys.executable,
            str(AUDIT_SCRIPT_PATH),
            "--project-dir",
            str(tmp_path),
            "--format",
            "json",
            "--strict",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["passed"] is False
    assert payload["undocumented_waivers_count"] >= 2
    undocumented_kinds = {
        item["kind"] for item in payload["waivers"] if not item.get("justified")
    }
    assert undocumented_kinds >= {"Pragma_Assume", "SPARK_Mode_Off"}


@pytest.mark.regression
def test_ada_spark_pro_gnatprove_162_and_os_split_gnat_toolchain_alignment() -> None:
    """Verify ``gnatprove >= 16.2.0`` (``gnatprove-16.2.0-1+``) and OS-split GNAT FSF bounds."""
    skill_md = SKILL_MD_PATH.read_text(encoding="utf-8")
    toolchain_md = (REFERENCES_DIR / "toolchain-alire-and-ci.md").read_text(
        encoding="utf-8"
    )
    verifier_md = SPARK_VERIFIER_AGENT_PATH.read_text(encoding="utf-8")
    combined_docs = "\n".join((
        skill_md,
        toolchain_md,
        (REFERENCES_DIR / "standards-and-ada2022-subset.md").read_text(
            encoding="utf-8"
        ),
        (REFERENCES_DIR / "contracts-ghost-and-proofs.md").read_text(encoding="utf-8"),
        verifier_md,
    ))

    for required_token in (
        "GNATprove >= 16.2.0",
        'gnatprove = ">=16.2.0"',
        "gnatprove-16.2.0-1",
        "gnat-16.2.0-pre0+",
        "gnat-16.1.0-1+",
        "macOS `27.0+`",
        "alr toolchain --select gnat_native=16.2.0-pre0",
    ):
        assert required_token in combined_docs, (
            f"Missing required GNAT FSF / GNATprove version token '{required_token}'"
        )

    toolchain_urls = _extract_parsed_urls(toolchain_md)
    assert any(
        parsed.scheme == "https"
        and parsed.hostname == "github.com"
        and parsed.path == "/alire-project/GNAT-FSF-builds/releases"
        for parsed in toolchain_urls
    ), "toolchain-alire-and-ci.md must link alire-project/GNAT-FSF-builds releases"

    stale_gnatprove_tokens = (
        "gnatprove 16.1+",
        "GNATprove 16.1+",
        "gnatprove=16.1.0",
        'gnatprove = "^16.2.0"',
        'gnatprove = "^16.1.0"',
        "gnatprove 16.2+",
        "GNATprove 16.2+",
    )
    for stale_token in stale_gnatprove_tokens:
        assert stale_token not in combined_docs, (
            f"Stale GNATprove version bound '{stale_token}' found in ada-spark-pro suite"
        )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("sample", "expected_scoped_flags"),
    [
        pytest.param(
            "alr --non-interactive exec -- gnatformat -P foo.gpr --check",
            [False],
            id="unscoped-project-then-check",
        ),
        pytest.param(
            "gnatformat --check -P foo.gpr",
            [False],
            id="unscoped-check-then-project",
        ),
        pytest.param(
            "gnatformat -Pfoo.gpr --check",
            [False],
            id="unscoped-compact-project-flag",
        ),
        pytest.param(
            "gnatformat --check --project=foo.gpr",
            [False],
            id="unscoped-long-project-flag",
        ),
        pytest.param(
            "alr --non-interactive exec -- gnatformat \\\n  -P foo.gpr \\\n  --check",
            [False],
            id="unscoped-multiline-continuation",
        ),
        pytest.param(
            "gnatformat -P foo.gpr --check && echo --no-subprojects",
            [False],
            id="unscoped-flag-on-later-chained-command",
        ),
        pytest.param(
            "gnatformat -P foo.gpr --no-subprojects-extra --check",
            [False],
            id="unscoped-prefix-collision-flag",
        ),
        pytest.param(
            "gnatformat -P foo.gpr --no-subprojects --check",
            [True],
            id="scoped-between-project-and-check",
        ),
        pytest.param(
            "gnatformat --no-subprojects -P foo.gpr --check",
            [True],
            id="scoped-before-project-and-check",
        ),
        pytest.param(
            "gnatformat -P foo.gpr --check --no-subprojects",
            [True],
            id="scoped-after-project-and-check",
        ),
        pytest.param(
            "gnatformat --check --no-subprojects -P foo.gpr",
            [True],
            id="scoped-reverse-order-between",
        ),
        pytest.param(
            "gnatformat --check -P foo.gpr --no-subprojects",
            [True],
            id="scoped-reverse-order-trailing",
        ),
        pytest.param(
            (
                "alr --non-interactive exec -- gnatformat \\\n"
                "  -P foo.gpr \\\n"
                "  --no-subprojects \\\n"
                "  --check"
            ),
            [True],
            id="scoped-multiline-continuation",
        ),
        pytest.param(
            (
                "`gnatformat -P a.gpr --no-subprojects --check` && "
                "`gnatformat -P b.gpr --check`"
            ),
            [True, False],
            id="mixed-two-commands-same-line",
        ),
        pytest.param(
            "gnatformat -P foo.gpr",
            [],
            id="ignored-in-place-format-without-check",
        ),
        pytest.param(
            "gnatformat --no-subprojects --check",
            [],
            id="ignored-prose-summary-without-project",
        ),
    ],
)
def test_gnatformat_project_check_scanner_flag_orders_and_edge_cases(
    sample: str,
    expected_scoped_flags: list[bool],
) -> None:
    """Verify the ``gnatformat`` scanner detects both flag orders and ``--no-subprojects`` placement."""
    findings = _find_gnatformat_project_checks(sample)
    assert [item.has_no_subprojects for item in findings] == expected_scoped_flags


@pytest.mark.unit
@pytest.mark.parametrize(
    ("sample", "expected_non_interactive_flags"),
    [
        pytest.param(
            "alr exec -- gnatformat -P foo.gpr --no-subprojects --check",
            [False],
            id="bare-alr-exec",
        ),
        pytest.param(
            (
                "`alr --non-interactive build --validation` && "
                "`alr exec -- gnatformat -P foo.gpr --no-subprojects --check`"
            ),
            [False],
            id="bare-alr-exec-after-chained-non-interactive-command",
        ),
        pytest.param(
            "alr exec -- \\\n  gnatformat -P foo.gpr --no-subprojects --check",
            [False],
            id="bare-alr-exec-multiline",
        ),
        pytest.param(
            "alr --non-interactive exec -- gnatformat -P foo.gpr --no-subprojects --check",
            [True],
            id="non-interactive-alr-exec",
        ),
        pytest.param(
            "alr -C crate --non-interactive exec -- gnatformat -P foo.gpr --no-subprojects --check",
            [True],
            id="non-interactive-with-extra-alr-flag",
        ),
    ],
)
def test_alr_exec_gnatformat_scanner_non_interactive_detection(
    sample: str,
    expected_non_interactive_flags: list[bool],
) -> None:
    """Verify the ``alr exec -- gnatformat`` scanner detects missing ``--non-interactive`` flags."""
    findings = _find_alr_gnatformat_execs(sample)
    assert [item.has_non_interactive for item in findings] == (
        expected_non_interactive_flags
    )


@pytest.mark.regression
def test_ada_spark_pro_and_local_ci_matrix_gnatformat_docs_aligned() -> None:
    """Verify Issue #82 scoped ``gnatformat`` commands across ``ada-spark-pro``, ``ada-pro``, and ``local-ci-matrix.md``."""
    skill_md_text = SKILL_MD_PATH.read_text(encoding="utf-8")
    expected_spark_skill_cmd = (
        "alr --non-interactive exec -- gnatformat "
        "-P <project_name>.gpr --no-subprojects --check"
    )
    assert expected_spark_skill_cmd in skill_md_text, (
        "skills/ada-spark-pro/SKILL.md must invoke scoped non-interactive gnatformat: "
        f"{expected_spark_skill_cmd!r}"
    )

    spark_toolchain_path = REFERENCES_DIR / "toolchain-alire-and-ci.md"
    spark_toolchain_text = spark_toolchain_path.read_text(encoding="utf-8")
    expected_crate_cmd = (
        "alr --non-interactive exec -- gnatformat "
        "-P <crate>.gpr --no-subprojects --check"
    )
    for required_token in ("gnatformat_bin", "--no-subprojects", expected_crate_cmd):
        assert required_token in spark_toolchain_text, (
            f"Missing required Issue #82 token {required_token!r} in "
            f"{spark_toolchain_path.relative_to(REPO_ROOT)}"
        )

    assert ADA_PRO_TOOLCHAIN_REF_PATH.is_file(), (
        f"Missing {ADA_PRO_TOOLCHAIN_REF_PATH.relative_to(REPO_ROOT)}"
    )
    ada_pro_toolchain_text = ADA_PRO_TOOLCHAIN_REF_PATH.read_text(encoding="utf-8")
    assert expected_crate_cmd in ada_pro_toolchain_text, (
        "skills/ada-pro/references/toolchain-sanitizers-testing-and-ci.md must use "
        f"{expected_crate_cmd!r}"
    )

    assert LOCAL_CI_MATRIX_PATH.is_file(), (
        f"Missing {LOCAL_CI_MATRIX_PATH.relative_to(REPO_ROOT)}"
    )
    matrix_rows = [
        line
        for line in LOCAL_CI_MATRIX_PATH.read_text(encoding="utf-8").splitlines()
        if line.startswith("|")
    ]
    for skill_marker in ("`/ada-pro`", "`/ada-spark-pro`"):
        matching_rows = [row for row in matrix_rows if skill_marker in row]
        assert len(matching_rows) == 1, (
            f"Expected exactly 1 local-ci-matrix.md row for {skill_marker}, "
            f"found {len(matching_rows)}"
        )
        assert expected_crate_cmd in matching_rows[0], (
            f"local-ci-matrix.md row for {skill_marker} must use "
            f"{expected_crate_cmd!r}; got: {matching_rows[0]}"
        )


@pytest.mark.regression
def test_repo_wide_skills_and_agents_gnatformat_checks_require_no_subprojects() -> None:
    """Enforce zero unscoped ``gnatformat -P ... --check`` examples across ``skills/`` and ``agents/``."""
    discovered_files: set[str] = set()
    unscoped_violations: list[str] = []

    for path in _iter_skill_and_agent_text_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel_path = path.relative_to(REPO_ROOT).as_posix()
        findings = _find_gnatformat_project_checks(text)
        if findings:
            discovered_files.add(rel_path)
            unscoped_violations.extend(
                f"{rel_path}:{item.line_no}: {item.command}"
                for item in findings
                if not item.has_no_subprojects
            )

    missing_expected = sorted(EXPECTED_GNATFORMAT_CHECK_FILES - discovered_files)
    assert not missing_expected, (
        "Repo-wide gnatformat check scan missed expected files (vacuity guard): "
        f"{missing_expected}; discovered={sorted(discovered_files)}"
    )
    assert not unscoped_violations, (
        "Unscoped gnatformat project --check invocation(s) missing --no-subprojects:\n"
        + "\n".join(f"  - {entry}" for entry in unscoped_violations)
    )


@pytest.mark.regression
def test_repo_wide_skills_and_agents_alr_exec_gnatformat_requires_non_interactive() -> (
    None
):
    """Enforce ``--non-interactive`` on every ``alr ... exec -- gnatformat`` across ``skills/`` and ``agents/``."""
    discovered_files: set[str] = set()
    interactive_violations: list[str] = []

    for path in _iter_skill_and_agent_text_files():
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        rel_path = path.relative_to(REPO_ROOT).as_posix()
        findings = _find_alr_gnatformat_execs(text)
        if findings:
            discovered_files.add(rel_path)
            interactive_violations.extend(
                f"{rel_path}:{item.line_no}: {item.command}"
                for item in findings
                if not item.has_non_interactive
            )

    missing_expected = sorted(EXPECTED_GNATFORMAT_CHECK_FILES - discovered_files)
    assert not missing_expected, (
        "Repo-wide alr exec gnatformat scan missed expected files (vacuity guard): "
        f"{missing_expected}; discovered={sorted(discovered_files)}"
    )
    assert not interactive_violations, (
        "Interactive alr exec -- gnatformat invocation(s) missing --non-interactive:\n"
        + "\n".join(f"  - {entry}" for entry in interactive_violations)
    )


@pytest.mark.e2e
def test_ada_spark_pro_verify_script_executes_when_alr_present() -> None:
    """Execute `skills/ada-spark-pro/scripts/verify_spark_ada.sh` end-to-end when `alr` is available."""
    alr_env = _alr_env_if_available()
    if alr_env is None:
        pytest.skip(
            "Skipping live SPARK Ada proof verification: 'alr' is not available on PATH"
        )

    assert VERIFY_SCRIPT_PATH.is_file(), "Missing verify_spark_ada.sh"
    result = subprocess.run(
        [str(VERIFY_SCRIPT_PATH)],
        env=alr_env,
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, (
        f"verify_spark_ada.sh failed (exit {result.returncode}):\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )
