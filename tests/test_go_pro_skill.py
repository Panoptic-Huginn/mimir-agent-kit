"""Integration and structural verification tests for the go-pro skill bundle."""

import os
import re
import shutil
import subprocess
import tomllib
from typing import TYPE_CHECKING, Any

import pytest
import yaml

from tests.test_plugin_integrity import MAX_PLUGIN_SKILL_BODY_BYTES, REPO_ROOT


if TYPE_CHECKING:
    from pathlib import Path


GO_PRO_DIR = REPO_ROOT / "skills" / "go-pro"
SKILL_MD_PATH = GO_PRO_DIR / "SKILL.md"
REFERENCES_DIR = GO_PRO_DIR / "references"
EXAMPLES_DIR = GO_PRO_DIR / "examples"
SCRIPTS_DIR = GO_PRO_DIR / "scripts"
VERIFY_SCRIPT_PATH = SCRIPTS_DIR / "verify_go_modern.sh"

MAX_SKILL_TOTAL_LINES = 220
MIN_GO_VERSION = (1, 27, 4)
EM_DASH_CHAR = "\u2014"

EXPECTED_REFERENCE_ANCHORS: dict[str, set[str]] = {
    "language-and-stdlib-127.md": {
        "go-126-to-1274-language-features",
        "json-v2-and-streaming-jsontext",
        "standard-uuid-errors-and-os-root",
        "post-quantum-cryptography-and-fips-140",
    },
    "concurrency-runtime-testing.md": {
        "structured-goroutines-with-waitgroupgo",
        "deterministic-time-with-testingsynctest",
        "goroutine-leak-profiling-and-http-test-servers",
        "benchmarks-gc-small-allocator-and-simd",
    },
    "architecture-pixi-and-style.md": {
        "google-go-styleguide-hierarchy",
        "subtraction-design-and-module-layout",
        "pixi-minimum-bounds-and-cgo-policy",
        "multi-arch-cross-compilation-and-rva23",
        "tool-directives-linters-and-go-fix-modernizers",
    },
    "dsa-and-gpu-network-infra.md": {
        "dsa-interview-patterns-in-go-1274",
        "generic-heaps-graphs-and-iterators",
        "gpuaas-network-lifecycle-and-staged-rollouts",
        "netip-observability-and-linux-datapath",
    },
}

EXPECTED_EXAMPLE_PACKAGES: dict[str, tuple[str, str]] = {
    "modern_api": ("modern_api.go", "modern_api_test.go"),
    "concurrent_service": ("service.go", "service_test.go"),
    "dsa_patterns": ("dsa.go", "dsa_test.go"),
    "netinfra_fabric": ("fabric.go", "fabric_test.go"),
}

FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})")
ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+#+\s*)?$")
INLINE_LINK_LABEL_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
INLINE_CODE_SPAN_RE = re.compile(r"`[^`]*`")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
GO_VERSION_RE = re.compile(r"\bgo(\d+)\.(\d+)(?:\.(\d+))?\b")


def _split_frontmatter(markdown_text: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter and Markdown body from a SKILL.md document.

    Args:
        markdown_text: Raw UTF-8 text of the SKILL.md file.

    Returns:
        Tuple containing `(frontmatter_mapping, markdown_body)`.
    """
    assert markdown_text.startswith("---\n"), (
        "SKILL.md must open with YAML frontmatter delimiter ---"
    )
    _, rest = markdown_text.split("---\n", 1)
    raw_yaml, body = rest.split("\n---\n", 1)
    parsed = yaml.safe_load(raw_yaml)
    assert isinstance(parsed, dict)
    return parsed, body.lstrip("\n")


def _iter_non_fenced_lines(markdown_text: str) -> list[tuple[int, str]]:
    """Yield `(1-based line_number, line)` outside YAML frontmatter and code fences.

    Args:
        markdown_text: Full Markdown file contents.

    Returns:
        List of `(line_number, line_text)` pairs outside fenced blocks.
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


def _has_go_1274_or_pixi() -> bool:
    """Check whether Go >= 1.27.4 or Pixi is available on `PATH`.

    Returns:
        True when live Go 1.27.4+ verification can execute on this host.
    """
    go_bin = shutil.which("go")
    if go_bin is not None:
        proc = subprocess.run(
            [go_bin, "version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode == 0:
            match = GO_VERSION_RE.search(proc.stdout)
            if match is not None:
                major = int(match.group(1))
                minor = int(match.group(2))
                patch = int(match.group(3) or "0")
                if (major, minor, patch) >= MIN_GO_VERSION:
                    return True
    return shutil.which("pixi") is not None


@pytest.mark.integration
def test_go_pro_skill_frontmatter_line_and_byte_caps() -> None:
    """Validate `skills/go-pro/SKILL.md` frontmatter, <220 line cap, and <24 KB body cap."""
    assert SKILL_MD_PATH.is_file(), "Missing skills/go-pro/SKILL.md"
    raw_text = SKILL_MD_PATH.read_text(encoding="utf-8")
    total_lines = len(raw_text.splitlines())
    assert total_lines < MAX_SKILL_TOTAL_LINES, (
        f"skills/go-pro/SKILL.md has {total_lines} lines (must be < {MAX_SKILL_TOTAL_LINES})"
    )

    frontmatter, body = _split_frontmatter(raw_text)
    assert frontmatter.get("name") == "go-pro"
    description = str(frontmatter.get("description", "")).strip()
    assert len(description) >= 80
    assert "1.27" in description
    assert "Pixi" in description or "pixi" in description

    metadata = frontmatter.get("metadata")
    assert isinstance(metadata, dict)
    assert metadata.get("publisher") == "jamielapointe"
    assert str(metadata.get("version", "")).startswith("v")

    body_bytes = len(body.encode("utf-8"))
    assert body_bytes < MAX_PLUGIN_SKILL_BODY_BYTES, (
        f"skills/go-pro/SKILL.md body is {body_bytes} bytes (>= {MAX_PLUGIN_SKILL_BODY_BYTES})"
    )


@pytest.mark.integration
def test_go_pro_zero_em_dashes_or_build_artifacts() -> None:
    """Ensure zero U+2014 em-dashes, HTML em-dash entities, or Pixi artifacts exist under `skills/go-pro/`."""
    assert GO_PRO_DIR.is_dir(), "Missing skills/go-pro directory"
    subdirs = {entry.name for entry in GO_PRO_DIR.iterdir() if entry.is_dir()}
    assert subdirs == {"examples", "references", "scripts"}

    forbidden_artifacts = {".pixi", "pixi.lock"}
    text_files_checked = 0
    for path in sorted(GO_PRO_DIR.rglob("*")):
        assert path.name not in forbidden_artifacts, (
            f"Forbidden build/lock artifact committed under skills/go-pro: {path.relative_to(REPO_ROOT)}"
        )
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        text_files_checked += 1
        rel_path = path.relative_to(REPO_ROOT)
        assert EM_DASH_CHAR not in content, f"Forbidden U+2014 found in {rel_path}"
        assert "&mdash;" not in content, f"Forbidden &mdash; entity found in {rel_path}"
        assert "&#8212;" not in content, f"Forbidden &#8212; entity found in {rel_path}"
        assert "&#x2014;" not in content.lower(), (
            f"Forbidden &#x2014; entity found in {rel_path}"
        )

    assert text_files_checked >= 15


@pytest.mark.integration
@pytest.mark.parametrize(
    ("ref_filename", "expected_anchors"),
    sorted(EXPECTED_REFERENCE_ANCHORS.items()),
)
def test_go_pro_references_and_canonical_anchors_exist(
    ref_filename: str,
    expected_anchors: set[str],
) -> None:
    """Validate all 4 `references/*.md` manuals and their canonical H2 GFM anchors."""
    ref_path = REFERENCES_DIR / ref_filename
    assert ref_path.is_file(), f"Missing reference manual: {ref_path}"
    anchors = _collect_gfm_anchors(ref_path)
    missing = expected_anchors - anchors
    assert not missing, (
        f"{ref_filename} is missing required H2 anchors {sorted(missing)}; found {sorted(anchors)}"
    )


@pytest.mark.integration
def test_go_pro_examples_and_verify_script_layout() -> None:
    """Validate `examples/pixi.toml`, `examples/go.mod`, all 4 Go packages, and `verify_go_modern.sh`."""
    discovered_refs = {p.name for p in REFERENCES_DIR.glob("*.md")}
    assert discovered_refs == set(EXPECTED_REFERENCE_ANCHORS)

    go_mod_path = EXAMPLES_DIR / "go.mod"
    assert go_mod_path.is_file()
    go_mod_text = go_mod_path.read_text(encoding="utf-8")
    assert "module example.com/mimir/gopro" in go_mod_text
    assert "go 1.27.4" in go_mod_text
    assert "require " not in go_mod_text, (
        "examples/go.mod must remain 100% stdlib with zero external module dependencies"
    )

    for pkg_dir_name, expected_files in EXPECTED_EXAMPLE_PACKAGES.items():
        pkg_dir = EXAMPLES_DIR / pkg_dir_name
        assert pkg_dir.is_dir(), f"Missing Go example package directory: {pkg_dir}"
        for go_filename in expected_files:
            go_file = pkg_dir / go_filename
            assert go_file.is_file(), (
                f"Missing Go example file: {go_file.relative_to(REPO_ROOT)}"
            )
            assert go_file.stat().st_size > 0

    assert VERIFY_SCRIPT_PATH.is_file()
    assert os.access(VERIFY_SCRIPT_PATH, os.X_OK), (
        "verify_go_modern.sh must be +x executable"
    )
    syntax_check = subprocess.run(
        ["bash", "-n", str(VERIFY_SCRIPT_PATH)],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert syntax_check.returncode == 0, (
        f"bash -n failed on verify_go_modern.sh: {syntax_check.stderr}"
    )


@pytest.mark.integration
def test_go_pro_markdown_links_and_heading_fragments_resolve() -> None:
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

    assert checked_links >= 10


@pytest.mark.integration
def test_go_pro_pixi_toml_minimum_bounds_and_local_toolchain() -> None:
    """Validate `examples/pixi.toml` via `tomllib` for `go-cgo >=1.27.4` bounds and `GOTOOLCHAIN`."""
    pixi_toml_path = EXAMPLES_DIR / "pixi.toml"
    assert pixi_toml_path.is_file()
    parsed = tomllib.loads(pixi_toml_path.read_text(encoding="utf-8"))

    workspace = parsed.get("workspace")
    assert isinstance(workspace, dict)
    assert workspace.get("channels") == ["conda-forge"]
    platforms = set(workspace.get("platforms", []))
    assert {"linux-64", "linux-aarch64", "osx-64", "osx-arm64"} <= platforms

    activation = parsed.get("activation")
    assert isinstance(activation, dict)
    activation_env = activation.get("env")
    assert isinstance(activation_env, dict)
    assert activation_env.get("GOTOOLCHAIN") == "local"

    dependencies = parsed.get("dependencies")
    assert isinstance(dependencies, dict)
    assert "go-cgo" in dependencies, (
        "examples/pixi.toml must declare go-cgo in [dependencies]"
    )

    for pkg_key in ("go", "go-cgo"):
        if pkg_key not in dependencies:
            continue
        spec_val = dependencies[pkg_key]
        spec_str = (
            spec_val
            if isinstance(spec_val, str)
            else str(spec_val.get("version", ""))
            if isinstance(spec_val, dict)
            else ""
        )
        assert spec_str.startswith(">="), (
            f"{pkg_key} version spec '{spec_str}' in examples/pixi.toml must use a '>=' minimum bound"
        )
        assert "==" not in spec_str, (
            f"{pkg_key} version spec '{spec_str}' must not use exact '==' pinning"
        )
        assert ".*" not in spec_str, (
            f"{pkg_key} version spec '{spec_str}' must not use wildcard '.*' pinning"
        )


@pytest.mark.e2e
def test_go_pro_verify_script_executes_when_toolchain_present() -> None:
    """Run `verify_go_modern.sh skills/go-pro/examples` when Go >= 1.27.4 or Pixi is installed."""
    if not _has_go_1274_or_pixi():
        pytest.skip(
            "Skipping live Go verification: neither Go >= 1.27.4 nor pixi is on PATH"
        )

    result = subprocess.run(
        [str(VERIFY_SCRIPT_PATH), str(EXAMPLES_DIR)],
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, (
        f"verify_go_modern.sh failed (exit {result.returncode}):\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )


@pytest.mark.regression
def test_go_pro_verify_script_scanner_handles_go_string_literals(
    tmp_path: Path,
) -> None:
    """Ensure `verify_go_modern.sh` ignores `/*`, `//`, and `interface{}` inside Go strings."""
    if not _has_go_1274_or_pixi():
        pytest.skip(
            "Skipping scanner regression test: neither Go >= 1.27.4 nor pixi is on PATH"
        )

    clean_mod = tmp_path / "clean_mod"
    clean_mod.mkdir()
    (clean_mod / "go.mod").write_text(
        "module example.com/scan\n\ngo 1.27.4\n", encoding="utf-8"
    )
    (clean_mod / "scan.go").write_text(
        "package scan\n\n"
        'const GlobPattern = "/*.json"\n'
        'const DocLiteral = "legacy interface{} inside string"\n'
        "const RawBlock = `/* unclosed block inside raw string\n"
        "interface{}\n"
        "`\n\n"
        "// Passthrough returns v unchanged.\n"
        "func Passthrough(v any) any {\n"
        "\treturn v\n"
        "}\n",
        encoding="utf-8",
    )
    (clean_mod / "scan_test.go").write_text(
        "package scan\n\n"
        'import "testing"\n\n'
        "func TestPassthrough(t *testing.T) {\n"
        '\tconst endpoint = "https://example.invalid/v1"\n'
        "\tif got := Passthrough(endpoint); got != endpoint {\n"
        '\t\tt.Fatalf("Passthrough() = %v, want %v", got, endpoint)\n'
        "\t}\n"
        "}\n\n"
        "func BenchmarkPassthrough(b *testing.B) {\n"
        '\tconst hint = "for i := 0; i < b.N; i++"\n'
        "\tfor b.Loop() {\n"
        "\t\t_ = Passthrough(hint)\n"
        "\t}\n"
        "}\n",
        encoding="utf-8",
    )

    clean_res = subprocess.run(
        [str(VERIFY_SCRIPT_PATH), str(clean_mod)],
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert clean_res.returncode == 0, (
        f"Expected clean_mod with string literals to pass:\n{clean_res.stderr}"
    )

    bad_iface_mod = tmp_path / "bad_iface_mod"
    bad_iface_mod.mkdir()
    (bad_iface_mod / "go.mod").write_text(
        "module example.com/badiface\n\ngo 1.27.4\n",
        encoding="utf-8",
    )
    (bad_iface_mod / "bad.go").write_text(
        "package badiface\n\n"
        'const GlobPattern = "/*.json"\n\n'
        "func Bad() {\n"
        '\t_, _ = "https://example.invalid", interface{}(nil)\n'
        "}\n",
        encoding="utf-8",
    )
    bad_res = subprocess.run(
        [str(VERIFY_SCRIPT_PATH), str(bad_iface_mod)],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert bad_res.returncode != 0
    assert "Legacy empty-interface" in bad_res.stderr
