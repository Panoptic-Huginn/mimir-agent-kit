"""Unit, integration, regression, and E2E tests for the ada-pro skill suite."""

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import ParseResult, urlparse

import pytest
import yaml

from tests.e2e.conftest import oracle_validate_rule
from tests.test_plugin_integrity import MAX_PLUGIN_SKILL_BODY_BYTES, REPO_ROOT


ADA_PRO_DIR = REPO_ROOT / "skills" / "ada-pro"
SKILL_MD_PATH = ADA_PRO_DIR / "SKILL.md"
REFERENCES_DIR = ADA_PRO_DIR / "references"
EXAMPLES_DIR = ADA_PRO_DIR / "examples"
SCRIPTS_DIR = ADA_PRO_DIR / "scripts"
AUDIT_SCRIPT_PATH = SCRIPTS_DIR / "audit_ada_quality.py"
VERIFY_SCRIPT_PATH = SCRIPTS_DIR / "verify_ada_pro.sh"
SPARK_SAFETY_RULE_PATH = REPO_ROOT / "rules" / "spark-safety.md"
ADA_IDIOM_VERIFIER_PATH = REPO_ROOT / "agents" / "ada-idiom-verifier.md"

MAX_SKILL_DESCRIPTION_CHARS = 380
MAX_SKILL_STRIPPED_BODY_BYTES = 18_500
MAX_SKILL_BODY_LINES = 220
MAX_REFERENCE_LINES = 600
MAX_SPARK_RULE_BYTES = 3_000
EM_DASH_CHAR = "\u2014"

EXPECTED_REFERENCE_SHARDS = {
    "standards-and-modern-ada2022.md",
    "oop-raii-containers-and-memory.md",
    "contracts-concurrency-and-ffi.md",
    "toolchain-sanitizers-testing-and-ci.md",
}

EXPECTED_EXAMPLE_FILES = (
    EXAMPLES_DIR / "alire.toml",
    EXAMPLES_DIR / "halos_telemetry_hub.gpr",
    EXAMPLES_DIR / "gnat.adc",
    EXAMPLES_DIR / "gnat_validation.adc",
    EXAMPLES_DIR / "src" / "telemetry_domain.ads",
    EXAMPLES_DIR / "src" / "telemetry_domain.adb",
    EXAMPLES_DIR / "src" / "telemetry_arena.ads",
    EXAMPLES_DIR / "src" / "telemetry_arena.adb",
    EXAMPLES_DIR / "src" / "telemetry_dispatch.ads",
    EXAMPLES_DIR / "src" / "telemetry_dispatch.adb",
    EXAMPLES_DIR / "tests" / "alire.toml",
    EXAMPLES_DIR / "tests" / "halos_telemetry_hub_tests.gpr",
    EXAMPLES_DIR / "tests" / "src" / "telemetry_suite.adb",
)

REQUIRED_ACAA_URL_PATHS = (
    "/standards/ada22.html",
    "/standards/ada22_w_amd1.html",
    "/standards/22rm_w_amd1/html/RM-TOC.html",
    "/standards/22aarm_w_amd1/html/AA-TOC.html",
    "/standards/overview22.html",
    "/AI22-SUMMARY.HTML",
)

ACAA_HOSTNAMES = frozenset({"www.ada-auth.org", "ada-auth.org"})

REQUIRED_AUDIT_JSON_KEYS = {
    "project_dir",
    "artifacts_found",
    "max_stack_bytes",
    "hot_path",
    "gpr_issues",
    "escape_hatches",
    "undocumented_escape_hatches_count",
    "stack_frames_checked",
    "stack_violations",
    "abi_records_checked",
    "abi_violations",
    "passed",
}

FENCE_OPEN_RE = re.compile(r"^\s*(`{3,}|~{3,})")
ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+#+\s*)?$")
INLINE_LINK_LABEL_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
INLINE_CODE_SPAN_RE = re.compile(r"`[^`]*`")
MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HTTP_URL_RE = re.compile(r"https?://[^\s()<>[\]\"'`]+")
GNATFORMAT_PROJECT_CHECK_RE = re.compile(r"gnatformat\b[^\n]*-P\b[^\n]*--check")

EXPECTED_VERIFY_STEP_MARKERS = (
    "==> [1/5]",
    "==> [2/5]",
    "==> [3/5]",
    "==> [4/5]",
    "==> [5/5]",
    "[PASS]",
)

EXPECTED_LSAN_SUPPRESSION_RULES = (
    "leak:gnat__debug_pools__",
    "leak:aunit__test_suites__new_suite",
    "leak:aunit__test_suites__add_test",
    "leak:aunit__test_results__",
    "leak:aunit__format",
)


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
        Tuple containing ``(frontmatter_mapping, stripped_markdown_body)``.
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
    """Return ``(1-based line_number, line)`` outside YAML frontmatter and code fences.

    Args:
        markdown_text: Full Markdown file contents.

    Returns:
        List of ``(line_number, line_text)`` pairs outside fenced code blocks.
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
        heading_text: Raw heading text after ``#`` markers are stripped.

    Returns:
        Lowercase GFM heading slug without leading ``#``.
    """
    cleaned = INLINE_LINK_LABEL_RE.sub(r"\1", heading_text)
    cleaned = cleaned.translate(str.maketrans("", "", "`*~")).strip().lower()
    cleaned = re.sub(r"[^\w\s-]", "", cleaned)
    return cleaned.replace(" ", "-")


def _collect_gfm_anchors(md_path: Path) -> set[str]:
    """Collect all GFM heading anchor slugs (including duplicate ``-N`` suffixes).

    Args:
        md_path: Path to a Markdown document.

    Returns:
        Set of valid GFM anchor identifiers in ``md_path``.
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
    """Build an environment dict with ``~/.local/bin`` and ``~/.pixi/bin`` when ``alr`` exists.

    Returns:
        Environment dictionary containing ``alr`` on ``PATH``, or ``None`` if unavailable.
    """
    extra_bins = [
        str(Path.home() / ".local" / "bin"),
        str(Path.home() / ".pixi" / "bin"),
    ]
    current_path = os.environ.get("PATH", "")
    prefix = os.pathsep.join(extra_bins)
    augmented_path = f"{prefix}{os.pathsep}{current_path}" if current_path else prefix
    if shutil.which("alr", path=augmented_path) is None:
        return None
    return {**os.environ, "PATH": augmented_path}


def _run_audit_cli(
    project_dir: Path,
    *extra_args: str,
) -> subprocess.CompletedProcess[str]:
    """Invoke ``audit_ada_quality.py`` against ``project_dir`` via ``sys.executable``.

    Args:
        project_dir: Temporary or workspace crate root path.
        *extra_args: Additional CLI flags forwarded to ``audit_ada_quality.py``.

    Returns:
        Completed subprocess result with captured UTF-8 ``stdout`` and ``stderr``.
    """
    return subprocess.run(
        [
            sys.executable,
            str(AUDIT_SCRIPT_PATH),
            "--project-dir",
            str(project_dir),
            *extra_args,
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _write_clean_ada_fixture(project_dir: Path) -> None:
    """Populate a minimal compliant Ada 2022 project with ``.su`` and ``-gnatR2jms`` artifacts.

    Args:
        project_dir: Temporary directory receiving ``.gpr``, ``src/``, and ``obj/``.
    """
    src_dir = project_dir / "src"
    obj_dir = project_dir / "obj" / "validation"
    src_dir.mkdir(parents=True, exist_ok=True)
    obj_dir.mkdir(parents=True, exist_ok=True)

    (project_dir / "gnat.adc").write_text("pragma Ada_2022;\n", encoding="utf-8")
    (project_dir / "clean_hub.gpr").write_text(
        "project Clean_Hub is\n"
        '   for Source_Dirs use ("src");\n'
        '   for Object_Dir use "obj/validation";\n'
        "   package Compiler is\n"
        '      for Local_Configuration_Pragmas use "gnat.adc";\n'
        '      for Default_Switches ("Ada") use\n'
        '        ("-gnat2022", "-gnatwa", "-gnatwe", "-gnatw.X",\n'
        '         "-gnaty3aAbBcefhiIklnOprStux", "-gnatyM100",\n'
        '         "-fstack-usage", "-Wstack-usage=16384", "-gnatR2jms");\n'
        "   end Compiler;\n"
        "end Clean_Hub;\n",
        encoding="utf-8",
    )
    (src_dir / "hub.ads").write_text(
        "pragma Ada_2022;\n"
        "with Interfaces.C;\n"
        "package Hub is\n"
        "   type C_Sample is record\n"
        "      Valid   : Interfaces.C.C_bool;\n"
        "      Pad_1   : Interfaces.C.unsigned_char;\n"
        "      Pad_2   : Interfaces.C.unsigned_short;\n"
        "      Reading : Interfaces.C.unsigned;\n"
        "   end record\n"
        "     with Convention => C, Object_Size => 64;\n"
        "   for C_Sample use record\n"
        "      Valid   at 0 range 0 .. 7;\n"
        "      Pad_1   at 1 range 0 .. 7;\n"
        "      Pad_2   at 2 range 0 .. 15;\n"
        "      Reading at 4 range 0 .. 31;\n"
        "   end record;\n"
        "   function Encode (X : Float) return Interfaces.C.unsigned;\n"
        "end Hub;\n",
        encoding="utf-8",
    )
    (src_dir / "hub.adb").write_text(
        "pragma Ada_2022;\n"
        "with Ada.Unchecked_Conversion;\n"
        "package body Hub is\n"
        "   --  SAFETY: IEEE-754 binary32 and Interfaces.C.unsigned share exact\n"
        "   --  32-bit size and alignment across target ABIs.\n"
        "   function Float_Bits is new Ada.Unchecked_Conversion\n"
        "     (Source => Float,\n"
        "      Target => Interfaces.C.unsigned);\n"
        "\n"
        "   function Encode (X : Float) return Interfaces.C.unsigned is\n"
        "   begin\n"
        "      return Float_Bits (X);\n"
        "   end Encode;\n"
        "end Hub;\n",
        encoding="utf-8",
    )
    (obj_dir / "hub.su").write_text(
        "src/hub.adb:9:4:Encode\t64\tstatic\n"
        "src/hub.adb:14:4:Format_Label\t2048\tdynamic,bounded\n",
        encoding="utf-8",
    )
    rep_doc = [
        {
            "name": "Hub.C_Sample",
            "location": "hub.ads:4:9",
            "Object_Size": 64,
            "Value_Size": 64,
            "Alignment": 4,
            "record": [
                {"name": "Valid", "Position": 0, "First_Bit": 0, "Size": 8},
                {"name": "Pad_1", "Position": 1, "First_Bit": 0, "Size": 8},
                {"name": "Pad_2", "Position": 2, "First_Bit": 0, "Size": 16},
                {"name": "Reading", "Position": 4, "First_Bit": 0, "Size": 32},
            ],
        }
    ]
    (obj_dir / "hub.ads.json").write_text(
        json.dumps(rep_doc, indent=2),
        encoding="utf-8",
    )


def _write_synthetic_alire_crate(crate_dir: Path) -> None:
    """Create a synthetic root + ``tests/`` Alire crate with simulated external dep caches.

    Args:
        crate_dir: Temporary directory receiving the root crate and ``tests/`` sub-crate.
    """
    _write_clean_ada_fixture(crate_dir)
    (crate_dir / "alire.toml").write_text(
        'name = "clean_hub"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )

    tests_dir = crate_dir / "tests"
    tests_src = tests_dir / "src"
    tests_src.mkdir(parents=True, exist_ok=True)
    (tests_dir / "alire.toml").write_text(
        'name = "clean_hub_tests"\n'
        'version = "0.1.0"\n'
        "\n"
        "[[depends-on]]\n"
        'aunit = "^26.0.0"\n',
        encoding="utf-8",
    )
    (tests_dir / "clean_hub_tests.gpr").write_text(
        "project Clean_Hub_Tests is\n"
        '   for Source_Dirs use ("src");\n'
        '   for Object_Dir use "obj/validation";\n'
        '   for Exec_Dir use "bin";\n'
        "   package Compiler is\n"
        '      for Local_Configuration_Pragmas use "../gnat.adc";\n'
        '      for Default_Switches ("Ada") use\n'
        '        ("-gnat2022", "-gnatwa", "-gnatwe",\n'
        '         "-gnaty3aAbBcefhiIklnOprStux", "-gnatyM100",\n'
        '         "-fstack-usage", "-Wstack-usage=16384");\n'
        "   end Compiler;\n"
        "end Clean_Hub_Tests;\n",
        encoding="utf-8",
    )
    (tests_src / "hub_tests.adb").write_text(
        "pragma Ada_2022;\nprocedure Hub_Tests is\nbegin\n   null;\nend Hub_Tests;\n",
        encoding="utf-8",
    )

    # Plant stale external dependency cache in source crate to verify staging cleanup.
    stale_dep = tests_dir / "alire" / "cache" / "aunit_26.0.0" / "src"
    stale_dep.mkdir(parents=True, exist_ok=True)
    (stale_dep / "aunit-stale.ads").write_text(
        "package AUnit.Stale is X:Integer:=1; end;\n",
        encoding="utf-8",
    )


def _write_fake_alr_shim(bin_dir: Path) -> None:
    """Write a hermetic fake ``alr`` CLI shim into ``bin_dir`` for offline gate tests.

    Args:
        bin_dir: Directory placed first on ``PATH`` for the offline test subprocess.
    """
    alr_script = textwrap.dedent(
        f"""\
        #!{sys.executable}
        import json
        import os
        import sys
        from pathlib import Path

        LOG_PATH = Path(os.environ["FAKE_ALR_LOG"])
        AUNIT_REL = Path("alire/cache/dependencies/aunit_26.0.0/src/aunit-unformatted.ads")

        def log_event(event: dict[str, object]) -> None:
            with LOG_PATH.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event) + "\\n")

        def read_lsan_supp(lsan_options: str) -> tuple[str, list[str]]:
            for token in lsan_options.split(":"):
                if token.startswith("suppressions="):
                    supp_path = Path(token.split("=", 1)[1])
                    if not supp_path.is_file():
                        return str(supp_path), []
                    rules = [
                        line.strip()
                        for line in supp_path.read_text(encoding="utf-8").splitlines()
                        if line.strip() and not line.strip().startswith("#")
                    ]
                    return str(supp_path), rules
            return "", []

        def emit_validation_artifacts() -> None:
            obj_dir = Path.cwd() / "obj" / "validation"
            obj_dir.mkdir(parents=True, exist_ok=True)
            (obj_dir / "hub.su").write_text(
                "src/hub.adb:9:4:Encode\\t64\\tstatic\\n",
                encoding="utf-8",
            )
            rep_doc = [
                {{
                    "name": "Hub.C_Sample",
                    "location": "hub.ads:4:9",
                    "Object_Size": 64,
                    "Value_Size": 64,
                    "Alignment": 4,
                    "record": [
                        {{"name": "Valid", "Position": 0, "First_Bit": 0, "Size": 8}},
                        {{"name": "Pad_1", "Position": 1, "First_Bit": 0, "Size": 8}},
                        {{"name": "Pad_2", "Position": 2, "First_Bit": 0, "Size": 16}},
                        {{"name": "Reading", "Position": 4, "First_Bit": 0, "Size": 32}},
                    ],
                }}
            ]
            (obj_dir / "hub.ads.json").write_text(
                json.dumps(rep_doc, indent=2),
                encoding="utf-8",
            )

        def emit_sanitizer_runner() -> None:
            bin_path = Path.cwd() / "bin"
            bin_path.mkdir(parents=True, exist_ok=True)
            runner = bin_path / "synthetic_runner"
            runner_code = (
                "#!{sys.executable}\\n"
                "import json, os, sys\\n"
                "from pathlib import Path\\n"
                "lsan_opts = os.environ.get('LSAN_OPTIONS', '')\\n"
                "supp_path, rules = '', []\\n"
                "for tok in lsan_opts.split(':'):\\n"
                "    if tok.startswith('suppressions='):\\n"
                "        p = Path(tok.split('=', 1)[1])\\n"
                "        supp_path = str(p)\\n"
                "        if p.is_file():\\n"
                "            rules = [l.strip() for l in p.read_text(encoding='utf-8').splitlines() if l.strip() and not l.strip().startswith('#')]\\n"
                "event = {{\\n"
                "    'kind': 'sanitizer_runner',\\n"
                "    'cwd': str(Path.cwd()),\\n"
                "    'argv': sys.argv,\\n"
                "    'asan_options': os.environ.get('ASAN_OPTIONS', ''),\\n"
                "    'lsan_options': lsan_opts,\\n"
                "    'ubsan_options': os.environ.get('UBSAN_OPTIONS', ''),\\n"
                "    'tsan_options': os.environ.get('TSAN_OPTIONS', ''),\\n"
                "    'lsan_supp_path': supp_path,\\n"
                "    'lsan_supp_rules': rules,\\n"
                "}}\\n"
                "with Path(os.environ['FAKE_ALR_LOG']).open('a', encoding='utf-8') as fh:\\n"
                "    fh.write(json.dumps(event) + '\\\\n')\\n"
            )
            runner.write_text(runner_code, encoding="utf-8")
            runner.chmod(0o700)

        def main() -> int:
            args = sys.argv[1:]
            if args == ["--version"]:
                print("alr 2.1.1-fake")
                return 0
            if args and args[0] == "--non-interactive":
                args = args[1:]
            if not args:
                return 2
            sub, rest = args[0], args[1:]

            if sub == "update":
                aunit_file = Path.cwd() / AUNIT_REL
                aunit_file.parent.mkdir(parents=True, exist_ok=True)
                aunit_file.write_text(
                    "package AUnit.Unformatted is X:Integer:=1; end;\\n",
                    encoding="utf-8",
                )
                log_event({{"kind": "update", "cwd": str(Path.cwd())}})
                return 0

            if sub == "exec":
                cmd = rest[1:] if rest and rest[0] == "--" else rest
                if not cmd or cmd[0] != "gnatformat":
                    return 2
                fmt_args = cmd[1:]
                gpr_file = ""
                for idx, token in enumerate(fmt_args):
                    if token == "-P" and idx + 1 < len(fmt_args):
                        gpr_file = fmt_args[idx + 1]
                        break
                aunit_file = Path.cwd() / AUNIT_REL
                log_event({{
                    "kind": "gnatformat",
                    "cwd": str(Path.cwd()),
                    "gpr": gpr_file,
                    "args": fmt_args,
                    "has_aunit_dep": aunit_file.is_file(),
                }})
                if not gpr_file or not (Path.cwd() / gpr_file).is_file():
                    sys.stderr.write(f"missing gpr project: {{gpr_file}}\\n")
                    return 2
                if aunit_file.is_file() and "--no-subprojects" not in fmt_args:
                    sys.stderr.write(
                        f"{{aunit_file}} is not correctly formatted (external aunit dep)\\n"
                    )
                    return 1
                if os.environ.get("FAKE_GNATFORMAT_FAIL_GPR") == gpr_file:
                    sys.stderr.write(
                        f"{{gpr_file}}: first-party Ada source is not correctly formatted\\n"
                    )
                    return 1
                return 0

            if sub == "build" and "--validation" in rest:
                emit_validation_artifacts()
                log_event({{"kind": "build_validation", "cwd": str(Path.cwd()), "args": rest}})
                return 0

            if sub == "build":
                log_event({{"kind": "build_sanitizer", "cwd": str(Path.cwd()), "args": rest}})
                if os.environ.get("FAKE_ALR_NO_RUNNER_BIN") != "1":
                    emit_sanitizer_runner()
                return 0

            if sub == "test":
                log_event({{"kind": "test", "cwd": str(Path.cwd()), "args": rest}})
                return 0

            if sub == "run":
                lsan_opts = os.environ.get("LSAN_OPTIONS", "")
                supp_path, rules = read_lsan_supp(lsan_opts)
                log_event({{
                    "kind": "run_skip_build",
                    "cwd": str(Path.cwd()),
                    "args": rest,
                    "asan_options": os.environ.get("ASAN_OPTIONS", ""),
                    "lsan_options": lsan_opts,
                    "ubsan_options": os.environ.get("UBSAN_OPTIONS", ""),
                    "tsan_options": os.environ.get("TSAN_OPTIONS", ""),
                    "lsan_supp_path": supp_path,
                    "lsan_supp_rules": rules,
                }})
                return 0

            return 2

        raise SystemExit(main())
        """
    )
    alr_path = bin_dir / "alr"
    alr_path.write_text(alr_script, encoding="utf-8")
    alr_path.chmod(0o700)


def _write_fake_os_shims(
    bin_dir: Path,
    *,
    system_name: str,
    machine_name: str,
    allow_setarch: bool = True,
) -> None:
    """Write fake ``uname`` (and optional Linux ``setarch``) shims into ``bin_dir``.

    Args:
        bin_dir: Directory placed first on ``PATH`` for the offline test subprocess.
        system_name: Value returned by ``uname -s`` (e.g. ``Linux`` or ``Darwin``).
        machine_name: Value returned by ``uname -m`` (e.g. ``x86_64`` or ``arm64``).
        allow_setarch: Whether ``setarch <arch> -R`` succeeds or fails with exit 1.
    """
    uname_path = bin_dir / "uname"
    uname_path.write_text(
        textwrap.dedent(
            f"""\
            #!{sys.executable}
            import sys
            args = sys.argv[1:]
            print({machine_name!r} if "-m" in args else {system_name!r})
            """
        ),
        encoding="utf-8",
    )
    uname_path.chmod(0o700)

    if system_name == "Linux":
        setarch_path = bin_dir / "setarch"
        setarch_path.write_text(
            textwrap.dedent(
                f"""\
                #!{sys.executable}
                import json
                import os
                import subprocess
                import sys
                from pathlib import Path

                args = sys.argv[1:]
                with Path(os.environ["FAKE_ALR_LOG"]).open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({{"kind": "setarch", "args": args}}) + "\\n")
                if not {allow_setarch!r}:
                    raise SystemExit(1)
                cmd = args[2:] if len(args) >= 2 and args[1] == "-R" else args
                if cmd == ["true"]:
                    raise SystemExit(0)
                raise SystemExit(subprocess.run(cmd, check=False).returncode)
                """
            ),
            encoding="utf-8",
        )
        setarch_path.chmod(0o700)


@dataclass(slots=True, frozen=True, kw_only=True)
class _OfflineVerifyOptions:
    """Configuration options for offline hermetic ``verify_ada_pro.sh`` execution."""

    fake_os: tuple[str, str] | None = None
    allow_setarch: bool = True
    fail_gpr: str = ""
    emit_runner_bin: bool = True
    tmpdir_trailing_slash: bool = False


def _assert_cleaned_under_tmpdir(recorded_path: str, tmp_root: Path) -> None:
    """Assert a staged path ran under ``tmp_root`` (symlink-safe) and was removed on EXIT.

    Args:
        recorded_path: Filesystem path recorded by the fake shim during script execution.
        tmp_root: Isolated ``TMPDIR`` root passed to ``verify_ada_pro.sh``.
    """
    assert recorded_path, "Expected non-empty path recorded under TMPDIR"
    assert "//" not in recorded_path, (
        f"Double slash detected in TMPDIR-derived path: {recorded_path}"
    )
    recorded = Path(recorded_path)
    assert recorded.resolve().is_relative_to(tmp_root.resolve()), (
        f"Path {recorded_path!r} escaped isolated TMPDIR {str(tmp_root)!r}"
    )
    assert not recorded.exists(), (
        f"Staged artifact survived verify_ada_pro.sh EXIT cleanup: {recorded_path}"
    )
    assert list(tmp_root.iterdir()) == [], (
        "verify_ada_pro.sh leaked temporary files after EXIT cleanup"
    )


def _run_verify_script_offline(
    run_dir: Path,
    crate_dir: Path,
    options: _OfflineVerifyOptions | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[dict[str, Any]], Path]:
    """Execute ``verify_ada_pro.sh`` offline using hermetic ``alr`` / OS shims.

    Args:
        run_dir: Isolated scratch directory for fake bins, fake HOME, TMPDIR, and log.
        crate_dir: Target synthetic Alire crate passed as ``$1`` to ``verify_ada_pro.sh``.
        options: Optional OS/shim toggles controlling simulated platform and failure modes.

    Returns:
        Tuple of ``(completed_process, parsed_log_events, isolated_tmpdir)``.
    """
    opts = options if options is not None else _OfflineVerifyOptions()
    fake_bin = run_dir / "bin"
    fake_home = run_dir / "home"
    tmp_root = run_dir / "tmp"
    log_path = run_dir / "alr_events.jsonl"
    fake_bin.mkdir(parents=True, exist_ok=True)
    fake_home.mkdir(parents=True, exist_ok=True)
    tmp_root.mkdir(parents=True, exist_ok=True)

    _write_fake_alr_shim(fake_bin)
    if opts.fake_os is not None:
        _write_fake_os_shims(
            fake_bin,
            system_name=opts.fake_os[0],
            machine_name=opts.fake_os[1],
            allow_setarch=opts.allow_setarch,
        )

    tmpdir_env = f"{tmp_root}{os.sep}" if opts.tmpdir_trailing_slash else str(tmp_root)
    env: dict[str, str] = {
        "HOME": str(fake_home),
        "PATH": os.pathsep.join((
            str(fake_bin),
            str(Path(sys.executable).parent),
            "/usr/bin",
            "/bin",
        )),
        "TMPDIR": tmpdir_env,
        "FAKE_ALR_LOG": str(log_path),
    }
    if opts.fail_gpr:
        env["FAKE_GNATFORMAT_FAIL_GPR"] = opts.fail_gpr
    if not opts.emit_runner_bin:
        env["FAKE_ALR_NO_RUNNER_BIN"] = "1"

    proc = subprocess.run(
        [str(VERIFY_SCRIPT_PATH), str(crate_dir)],
        env=env,
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    events = (
        [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        if log_path.is_file()
        else []
    )
    return proc, events, tmp_root


@pytest.mark.unit
def test_ada_pro_bundled_scripts_executable_and_shell_syntax() -> None:
    """Verify executable permissions, ``bash -n`` syntax, and ``--help`` on bundled CLIs."""
    assert AUDIT_SCRIPT_PATH.is_file(), (
        "Missing skills/ada-pro/scripts/audit_ada_quality.py"
    )
    assert os.access(AUDIT_SCRIPT_PATH, os.X_OK), "audit_ada_quality.py must be +x"
    assert VERIFY_SCRIPT_PATH.is_file(), (
        "Missing skills/ada-pro/scripts/verify_ada_pro.sh"
    )
    assert os.access(VERIFY_SCRIPT_PATH, os.X_OK), "verify_ada_pro.sh must be +x"

    bash_check = subprocess.run(
        ["bash", "-n", str(VERIFY_SCRIPT_PATH)],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert bash_check.returncode == 0, f"bash -n failed: {bash_check.stderr}"

    sh_help = subprocess.run(
        [str(VERIFY_SCRIPT_PATH), "--help"],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert sh_help.returncode == 0
    assert "Usage:" in sh_help.stdout
    assert "--no-subprojects --check" in sh_help.stdout

    py_help = subprocess.run(
        [sys.executable, str(AUDIT_SCRIPT_PATH), "--help"],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert py_help.returncode == 0
    assert "--hot-path" in py_help.stdout
    assert "--allow-gnat-extensions" in py_help.stdout


@pytest.mark.unit
def test_audit_ada_quality_clean_project_json_and_markdown(tmp_path: Path) -> None:
    """Verify a compliant Ada 2022 crate passes all 4 checks and skips ``alire/`` caches."""
    _write_clean_ada_fixture(tmp_path)
    # Plant dirty vendor artifacts under alire/ to confirm cache isolation.
    alire_cache = tmp_path / "alire" / "cache" / "vendor_dep"
    alire_cache.mkdir(parents=True)
    (alire_cache / "vendor.gpr").write_text(
        "project Vendor is\n"
        "   package Compiler is\n"
        '      for Default_Switches ("Ada") use ("-gnatI", "-gnatX0");\n'
        "   end Compiler;\n"
        "end Vendor;\n",
        encoding="utf-8",
    )
    (alire_cache / "vendor.adb").write_text(
        "procedure Vendor is\n"
        "   pragma Suppress (All_Checks);\n"
        "begin\n"
        "   null;\n"
        "end Vendor;\n",
        encoding="utf-8",
    )

    proc = _run_audit_cli(tmp_path, "--format", "json", "--strict")
    assert proc.returncode == 0, f"Expected exit 0, got {proc.stderr}\n{proc.stdout}"
    payload = json.loads(proc.stdout)
    assert set(payload) >= REQUIRED_AUDIT_JSON_KEYS
    assert payload["passed"] is True
    assert payload["artifacts_found"] is True
    assert payload["max_stack_bytes"] == 16_384
    assert payload["hot_path"] is False
    assert payload["gpr_issues"] == []
    assert payload["undocumented_escape_hatches_count"] == 0
    assert len(payload["escape_hatches"]) == 1
    assert payload["escape_hatches"][0]["justified"] is True
    assert payload["stack_frames_checked"] == 2
    assert payload["stack_violations"] == []
    assert payload["abi_records_checked"] == 1
    assert payload["abi_violations"] == []

    md_proc = _run_audit_cli(tmp_path, "--format", "markdown", "--strict")
    assert md_proc.returncode == 0
    assert "[PASS]" in md_proc.stdout
    assert len(md_proc.stdout.splitlines()) <= 80


@pytest.mark.unit
def test_audit_ada_quality_gpr_hygiene_and_extensions_flag(tmp_path: Path) -> None:
    """Verify Check 1 catches ``-gnatI``, ``-gnatX0``, ``Global_Configuration_Pragmas``, home paths, and missing Ada 2022."""
    _write_clean_ada_fixture(tmp_path)
    (tmp_path / "gnat.adc").unlink()
    (tmp_path / "src" / "hub.ads").write_text(
        "package Hub is\n   X : constant Integer := 1;\nend Hub;\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "hub.adb").write_text("", encoding="utf-8")
    synthetic_home = "/" + "Users" + "/ci_runner_box/sdk"
    (tmp_path / "clean_hub.gpr").write_text(
        f"project Clean_Hub is\n"
        f'   for Source_Dirs use ("src", "{synthetic_home}");\n'
        f"   package Builder is\n"
        f'      for Global_Configuration_Pragmas use "bad.adc";\n'
        f"   end Builder;\n"
        f"   package Compiler is\n"
        f'      for Default_Switches ("Ada") use ("-gnatI", "-gnatX0");\n'
        f"   end Compiler;\n"
        f"end Clean_Hub;\n",
        encoding="utf-8",
    )

    proc = _run_audit_cli(tmp_path, "--format", "json", "--strict")
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["passed"] is False
    issue_kinds = {item["kind"] for item in payload["gpr_issues"]}
    assert issue_kinds >= {
        "Forbidden_Switch_gnatI",
        "Non_Standard_GNAT_Extensions",
        "Builder_Global_Configuration_Pragmas",
        "Hardcoded_Home_Path",
        "Missing_Ada_2022_Config",
    }

    # Fix all GPR issues except -gnatX0, then verify --allow-gnat-extensions permits it.
    (tmp_path / "clean_hub.gpr").write_text(
        "project Clean_Hub is\n"
        '   for Source_Dirs use ("src");\n'
        "   package Compiler is\n"
        '      for Default_Switches ("Ada") use ("-gnat2022", "-gnatX0");\n'
        "   end Compiler;\n"
        "end Clean_Hub;\n",
        encoding="utf-8",
    )
    strict_no_ext = _run_audit_cli(tmp_path, "--format", "json", "--strict")
    assert strict_no_ext.returncode == 1

    allowed_ext = _run_audit_cli(
        tmp_path,
        "--allow-gnat-extensions",
        "--format",
        "json",
        "--strict",
    )
    assert allowed_ext.returncode == 0
    assert json.loads(allowed_ext.stdout)["passed"] is True


@pytest.mark.unit
def test_audit_ada_quality_escape_hatch_safety_comments(tmp_path: Path) -> None:
    """Verify Check 2 enforces ``--  SAFETY:`` across unchecked constructs and multi-line comment blocks."""
    _write_clean_ada_fixture(tmp_path)
    (tmp_path / "src" / "arena.adb").write_text(
        "pragma Ada_2022;\n"
        "with Ada.Unchecked_Deallocate_Subpool;\n"
        "with Ada.Unchecked_Deallocation;\n"
        "with System.Address_To_Access_Conversions;\n"
        "procedure Arena is\n"
        "   type Int_Ptr is access Integer;\n"
        "   -- Ordinary comment without the required prefix.\n"
        "   procedure Bad_Free is new Ada.Unchecked_Deallocation (Integer, Int_Ptr);\n"
        "\n"
        "   pragma Suppress (Index_Check);\n"
        '   pragma Warnings (Off, "unused");\n'
        "\n"
        "   --  SAFETY: Multi-line rationale line 1 explaining subpool lifetime\n"
        "   --  line 2 scoped strictly to the enclosing RAII guard\n"
        "   --  line 3 no dangling references escape\n"
        "   --  line 4 finalized deterministically on scope exit.\n"
        "   procedure Release_Pool (H : in out System.Storage_Pools.Subpools.Subpool_Handle)\n"
        "     renames Ada.Unchecked_Deallocate_Subpool;\n"
        "   Target : aliased Integer := 7;\n"
        "   Ptr    : access Integer := Target'Unchecked_Access;\n"
        "begin\n"
        "   null;\n"
        "end Arena;\n",
        encoding="utf-8",
    )

    proc = _run_audit_cli(tmp_path, "--format", "json", "--strict")
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["passed"] is False
    assert payload["undocumented_escape_hatches_count"] == 4

    by_kind = {
        (item["kind"], item["justified"])
        for item in payload["escape_hatches"]
        if item["file"].endswith("arena.adb")
    }
    assert ("Unchecked_Deallocation", False) in by_kind
    assert ("Pragma_Suppress", False) in by_kind
    assert ("Pragma_Warnings_Off", False) in by_kind
    assert ("Unchecked_Access", False) in by_kind
    assert ("Unchecked_Deallocate_Subpool", True) in by_kind


@pytest.mark.unit
def test_audit_ada_quality_stack_usage_cold_vs_hot_path_and_missing_su(
    tmp_path: Path,
) -> None:
    """Verify Check 3 enforces 16384 B cold vs 4096 B static-only ``--hot-path`` and missing ``.su`` rules."""
    _write_clean_ada_fixture(tmp_path)

    # Fixture contains 2048 B dynamic,bounded frame: passes cold 16384 B, fails --hot-path!
    cold_ok = _run_audit_cli(tmp_path, "--format", "json", "--strict")
    assert cold_ok.returncode == 0

    hot_dynamic_fail = _run_audit_cli(
        tmp_path,
        "--hot-path",
        "--format",
        "json",
        "--strict",
    )
    assert hot_dynamic_fail.returncode == 1
    hot_payload = json.loads(hot_dynamic_fail.stdout)
    assert hot_payload["max_stack_bytes"] == 4_096
    assert hot_payload["hot_path"] is True
    assert len(hot_payload["stack_violations"]) == 1
    assert "non-static" in hot_payload["stack_violations"][0]["message"]

    # Static 5000 B frame passes cold 16384 B, fails --hot-path 4096 B; unbounded always fails.
    su_file = tmp_path / "obj" / "validation" / "hub.su"
    su_file.write_text(
        "src/hub.adb:9:4:Static_Medium\t5000\tstatic\n"
        "src/hub.adb:20:4:Wild_Recursion\t128\tunbounded\n",
        encoding="utf-8",
    )
    unbounded_fail = _run_audit_cli(tmp_path, "--format", "json", "--strict")
    assert unbounded_fail.returncode == 1
    assert any(
        "unbounded" in v["message"]
        for v in json.loads(unbounded_fail.stdout)["stack_violations"]
    )

    # Missing .su files fail --strict unless --allow-missing-artifacts is supplied.
    su_file.unlink()
    missing_strict = _run_audit_cli(tmp_path, "--format", "json", "--strict")
    assert missing_strict.returncode == 1
    assert json.loads(missing_strict.stdout)["passed"] is False

    missing_allowed = _run_audit_cli(
        tmp_path,
        "--allow-missing-artifacts",
        "--format",
        "json",
        "--strict",
    )
    assert missing_allowed.returncode == 0
    assert json.loads(missing_allowed.stdout)["passed"] is True


@pytest.mark.unit
def test_audit_ada_quality_gnatr2jms_padding_gaps_and_cpp_convention(
    tmp_path: Path,
) -> None:
    """Verify Check 4 catches bit-level padding gaps, missing explicit sizes, and unjustified ``Convention => CPP``."""
    _write_clean_ada_fixture(tmp_path)
    (tmp_path / "src" / "ffi_bad.ads").write_text(
        "pragma Ada_2022;\n"
        "with Interfaces.C;\n"
        "package Ffi_Bad is\n"
        "   type Leaky_Packet is record\n"
        "      Flag  : Interfaces.C.C_bool;\n"
        "      Count : Interfaces.C.unsigned;\n"
        "   end record\n"
        "     with Convention => C;\n"
        "\n"
        "   type Legacy_Class is tagged limited null record\n"
        "     with Convention => CPP;\n"
        "end Ffi_Bad;\n",
        encoding="utf-8",
    )
    # Write NDJSON / concatenated JSON objects to exercise non-array -gnatR2jms decoding.
    ndjson_line = json.dumps({
        "name": "Ffi_Bad.Leaky_Packet",
        "location": "ffi_bad.ads:4:9",
        "Size": 64,
        "Alignment": 4,
        "record": [
            {"name": "Flag", "Position": 0, "First_Bit": 0, "Size": 8},
            {"name": "Count", "Position": 4, "First_Bit": 0, "Size": 32},
        ],
    })
    (tmp_path / "obj" / "validation" / "ffi_bad.ads.json").write_text(
        f"{ndjson_line}\n",
        encoding="utf-8",
    )

    proc = _run_audit_cli(tmp_path, "--format", "json", "--strict")
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["passed"] is False
    abi_kinds = {item["kind"] for item in payload["abi_violations"]}
    assert abi_kinds >= {
        "Unjustified_Convention_CPP",
        "Missing_Explicit_C_Record_Size",
        "Unintended_Record_Padding_Gap",
    }

    md_proc = _run_audit_cli(tmp_path, "--format", "markdown")
    assert "[FAIL]" in md_proc.stdout
    assert "Leaky_Packet" in md_proc.stdout
    assert len(md_proc.stdout.splitlines()) <= 80


@pytest.mark.unit
def test_audit_ada_quality_justified_cpp_address_overlays_and_obj_dir_override(
    tmp_path: Path,
) -> None:
    """Verify justified ``Convention => CPP``, address overlays, ``--obj-dir``, and CLI error exit codes."""
    _write_clean_ada_fixture(tmp_path)
    custom_obj = tmp_path / "custom_build_artifacts"
    custom_obj.mkdir()
    shutil.copy2(tmp_path / "obj" / "validation" / "hub.su", custom_obj / "hub.su")
    shutil.copy2(
        tmp_path / "obj" / "validation" / "hub.ads.json",
        custom_obj / "hub.ads.json",
    )
    shutil.rmtree(tmp_path / "obj")
    (custom_obj / "hub.su").write_text(
        "src/hub.adb:9:4:Encode\t1024\tstatic\n",
        encoding="utf-8",
    )

    (tmp_path / "src" / "mmio_ok.ads").write_text(
        "pragma Ada_2022;\n"
        "with System.Address_To_Access_Conversions;\n"
        "with System.Storage_Elements;\n"
        "package Mmio_Ok is\n"
        "   -- SAFETY: Single-space SAFETY comment on legacy C++ vtable import.\n"
        "   type Vendor_Ifc is tagged limited null record\n"
        "     with Convention => CPP;\n"
        "\n"
        "   --  SAFETY: Fixed FSI MMIO watchdog register block mapped at 0x4000_0000.\n"
        "   package Reg_Ptrs is new System.Address_To_Access_Conversions (Integer);\n"
        "\n"
        "   Latch : Integer with Volatile;\n"
        "   --  SAFETY: Hardware register address from SoC TRM section 4.2.\n"
        "   for Latch'Address use System.Storage_Elements.To_Address (16#4000_0000#);\n"
        "\n"
        "   Callback_Target : aliased Integer := 0;\n"
        "   --  SAFETY: Library-level object lives for entire partition duration.\n"
        "   Ref : access Integer := Callback_Target'Unrestricted_Access;\n"
        "end Mmio_Ok;\n",
        encoding="utf-8",
    )

    ok_proc = _run_audit_cli(
        tmp_path,
        "--obj-dir",
        str(custom_obj),
        "--hot-path",
        "--max-stack-bytes",
        "2048",
        "--format",
        "json",
        "--strict",
    )
    assert ok_proc.returncode == 0, f"Unexpected failure: {ok_proc.stdout}"
    ok_payload = json.loads(ok_proc.stdout)
    assert ok_payload["passed"] is True
    assert ok_payload["max_stack_bytes"] == 2_048
    assert ok_payload["undocumented_escape_hatches_count"] == 0
    assert ok_payload["abi_violations"] == []

    bad_dir_proc = _run_audit_cli(tmp_path / "does_not_exist", "--strict")
    assert bad_dir_proc.returncode == 2


@pytest.mark.integration
def test_ada_pro_skill_frontmatter_and_context_budget() -> None:
    """Validate ``skills/ada-pro/SKILL.md`` v1 metadata, description bounds, H1, and <=18.5 KB body."""
    assert SKILL_MD_PATH.is_file(), "Missing skills/ada-pro/SKILL.md"
    raw_text = SKILL_MD_PATH.read_text(encoding="utf-8")
    frontmatter, body = _split_frontmatter(raw_text)

    assert frontmatter.get("name") == "ada-pro"
    description = str(frontmatter.get("description", "")).strip()
    assert 20 <= len(description) <= MAX_SKILL_DESCRIPTION_CHARS, (
        f"description is {len(description)} chars (must be <= {MAX_SKILL_DESCRIPTION_CHARS})"
    )
    assert "Ada 2022" in description
    assert "/ada-spark-pro" in description

    metadata = frontmatter.get("metadata")
    assert isinstance(metadata, dict)
    assert metadata.get("version") == "v1"
    assert metadata.get("publisher") == "jamielapointe"

    body_lines = body.splitlines()
    assert body_lines, "SKILL.md body must not be empty"
    assert body_lines[0].startswith("# "), "SKILL.md body must start with an H1 heading"
    assert len(body_lines) < MAX_SKILL_BODY_LINES, (
        f"SKILL.md body has {len(body_lines)} lines (>= {MAX_SKILL_BODY_LINES})"
    )

    body_bytes = len(body.encode("utf-8"))
    assert body_bytes <= MAX_SKILL_STRIPPED_BODY_BYTES, (
        f"skills/ada-pro/SKILL.md body is {body_bytes} B (> {MAX_SKILL_STRIPPED_BODY_BYTES} B)"
    )
    assert body_bytes < MAX_PLUGIN_SKILL_BODY_BYTES


@pytest.mark.integration
def test_ada_pro_reference_shards_single_read_budgets() -> None:
    """Validate exact 4 progressive-disclosure reference shards (<=600L, <24 KB each)."""
    assert REFERENCES_DIR.is_dir(), "Missing skills/ada-pro/references directory"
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
        assert byte_count < MAX_PLUGIN_SKILL_BODY_BYTES, (
            f"{shard_name} is {byte_count} bytes (>= {MAX_PLUGIN_SKILL_BODY_BYTES})"
        )


@pytest.mark.integration
def test_ada_pro_zero_em_dashes_and_zero_build_artifacts() -> None:
    """Assert 0 U+2014 em-dashes across docs/rule/subagent and 0 committed Alire build caches."""
    assert ADA_PRO_DIR.is_dir(), "Missing skills/ada-pro directory"
    assert SPARK_SAFETY_RULE_PATH.is_file(), "Missing rules/spark-safety.md"
    assert ADA_IDIOM_VERIFIER_PATH.is_file(), "Missing agents/ada-idiom-verifier.md"

    md_targets = [
        *sorted(ADA_PRO_DIR.rglob("*.md")),
        SPARK_SAFETY_RULE_PATH,
        ADA_IDIOM_VERIFIER_PATH,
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

    forbidden_artifacts = {"alire", "alire.lock", "obj", "bin", "config"}
    for entry in ADA_PRO_DIR.rglob("*"):
        assert entry.name not in forbidden_artifacts, (
            f"Forbidden build artifact committed: {entry.relative_to(REPO_ROOT)}"
        )


@pytest.mark.integration
def test_ada_pro_markdown_links_and_heading_anchors_resolve() -> None:
    """Verify every relative link and ``#heading-anchor`` in ``SKILL.md`` and ``references/*.md`` resolves."""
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
                    assert target_path.is_file()
                    assert target_path.suffix == ".md"
                    if target_path not in anchor_cache:
                        anchor_cache[target_path] = _collect_gfm_anchors(target_path)
                    valid_anchors = anchor_cache[target_path]
                    assert fragment in valid_anchors, (
                        f"Broken heading anchor '#{fragment}' in '{raw_target}' at "
                        f"{md_file.relative_to(REPO_ROOT)}:{line_no}; "
                        f"available={sorted(valid_anchors)}"
                    )

    assert checked_links >= 8


@pytest.mark.regression
def test_ada_pro_acaa_port80_urls_style_hierarchy_and_gnat16_guardrails() -> None:
    """Verify port-80 ACAA citations, zero ``https://`` ACAA links, 4-tier style hierarchy, and GNAT 16 guardrails."""
    skill_docs = [SKILL_MD_PATH, *sorted(REFERENCES_DIR.glob("*.md"))]
    combined_corpus = "\n".join(p.read_text(encoding="utf-8") for p in skill_docs)
    corpus_urls = _extract_parsed_urls(combined_corpus)
    acaa_http_paths = {
        parsed.path
        for parsed in corpus_urls
        if parsed.scheme == "http" and parsed.hostname == "www.ada-auth.org"
    }

    for expected_path in REQUIRED_ACAA_URL_PATHS:
        assert expected_path in acaa_http_paths, (
            f"Missing required port-80 ACAA standards URL path: {expected_path}"
        )

    for required_token in (
        "gnatformat",
        "-gnaty3aAbBcefhiIklnOprStux",
        "-gnatyM100",
        "ISO/IEC 8652:2023",
        "-gnato13",
        "-gnatI",
        "-gnatX0",
        "detect_leaks=0",
        "GNAT.Debug_Pools",
        "SAFETY:",
    ):
        assert required_token in combined_corpus, (
            f"Missing required style/GNAT-16 guardrail token '{required_token}' in ada-pro docs"
        )

    audited_files = [
        *(p for p in sorted(ADA_PRO_DIR.rglob("*")) if p.is_file()),
        SPARK_SAFETY_RULE_PATH,
        ADA_IDIOM_VERIFIER_PATH,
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
def test_mode_gated_spark_safety_rule_and_ada_idiom_verifier_schema() -> None:
    """Validate mode-gated ``rules/spark-safety.md`` (<=3,000 B) and ``agents/ada-idiom-verifier.md`` schema."""
    assert oracle_validate_rule(SPARK_SAFETY_RULE_PATH, root=REPO_ROOT) == []
    rule_raw = SPARK_SAFETY_RULE_PATH.read_text(encoding="utf-8")
    assert len(rule_raw.encode("utf-8")) <= MAX_SPARK_RULE_BYTES

    rule_fm, rule_body = _split_frontmatter(rule_raw)
    assert rule_fm.get("trigger") == "glob"
    assert rule_body.startswith("# ")
    assert "/ada-pro" in rule_body
    assert "/ada-spark-pro" in rule_body
    assert "ada-idiom-verifier" in rule_body
    assert "spark-proof-verifier" in rule_body

    agent_fm, agent_body = _split_frontmatter(
        ADA_IDIOM_VERIFIER_PATH.read_text(encoding="utf-8")
    )
    assert agent_fm.get("name") == "ada-idiom-verifier"
    assert len(str(agent_fm.get("description", "")).strip()) >= 20
    assert agent_fm.get("mainAgent") is False
    assert agent_fm.get("subagent") is True
    assert agent_fm.get("model") == "inherit"
    assert agent_fm.get("commandExecutionPolicy") == "sandbox"
    assert agent_fm.get("inheritMcp") is False
    assert agent_fm.get("inheritCustomizations") is True
    assert agent_fm.get("tools") == [
        "read_file",
        "run_command",
        "search_web",
        "send_message",
    ]
    assert agent_body.startswith("# ")
    assert len(agent_body.encode("utf-8")) < MAX_PLUGIN_SKILL_BODY_BYTES
    assert "audit_ada_quality.py" in agent_body
    agent_urls = _extract_parsed_urls(agent_body)
    assert any(
        parsed.scheme == "http" and parsed.hostname == "www.ada-auth.org"
        for parsed in agent_urls
    )


@pytest.mark.integration
def test_ada_pro_examples_crate_and_tests_subcrate_layout() -> None:
    """Validate ``skills/ada-pro/examples/`` library crate and ``tests/`` AUnit sub-crate manifests."""
    for expected_file in EXPECTED_EXAMPLE_FILES:
        assert expected_file.is_file(), (
            f"Missing expected example file: {expected_file.relative_to(REPO_ROOT)}"
        )
        assert expected_file.stat().st_size > 0

    raw_root_alire = (EXAMPLES_DIR / "alire.toml").read_text(encoding="utf-8")
    root_alire = tomllib.loads(raw_root_alire)
    assert root_alire.get("name") == "halos_telemetry_hub"
    depends_on = root_alire.get("depends-on")
    assert isinstance(depends_on, list)
    merged_root_deps: dict[str, Any] = {}
    for entry in depends_on:
        if isinstance(entry, dict):
            merged_root_deps.update(entry)
    assert merged_root_deps.get("gnat") == ">=16.1"
    assert "gnat-16.1.0-1+" in raw_root_alire
    assert "gnat-16.2.0-pre0+" in raw_root_alire
    assert set(merged_root_deps) <= {"gnat", "gnatformat_bin"}

    actions = root_alire.get("actions")
    assert isinstance(actions, list)
    assert any(isinstance(act, dict) and act.get("type") == "test" for act in actions)

    tests_alire = tomllib.loads(
        (EXAMPLES_DIR / "tests" / "alire.toml").read_text(encoding="utf-8")
    )
    tests_deps_list = tests_alire.get("depends-on")
    assert isinstance(tests_deps_list, list)
    merged_test_deps: dict[str, Any] = {}
    for entry in tests_deps_list:
        if isinstance(entry, dict):
            merged_test_deps.update(entry)
    assert "aunit" in merged_test_deps


@pytest.mark.regression
def test_ada_pro_os_split_gnat_fsf_and_repo_wide_gnatprove_162_bounds() -> None:
    """Verify macOS ``27.0+`` ``gnat-16.2.0-pre0+``, Linux ``gnat-16.1.0-1+``, and ``gnatprove >= 16.2.0`` repo-wide."""
    skill_md = SKILL_MD_PATH.read_text(encoding="utf-8")
    toolchain_md = (
        REFERENCES_DIR / "toolchain-sanitizers-testing-and-ci.md"
    ).read_text(encoding="utf-8")
    standards_md = (REFERENCES_DIR / "standards-and-modern-ada2022.md").read_text(
        encoding="utf-8"
    )
    verifier_md = ADA_IDIOM_VERIFIER_PATH.read_text(encoding="utf-8")
    combined_ada_pro = "\n".join((skill_md, toolchain_md, standards_md, verifier_md))

    for required_token in (
        "gnat-16.2.0-pre0+",
        "gnat-16.1.0-1+",
        "macOS `27.0+`",
        "alr toolchain --select gnat_native=16.2.0-pre0",
        "Not shipped in `gnat_native 16.1` or `16.2.0-pre0+`",
        "gnatprove >= 16.2.0",
        "gnatprove-16.2.0-1+",
    ):
        assert required_token in combined_ada_pro, (
            f"Missing required OS-split GNAT FSF / GNATprove token '{required_token}' in ada-pro"
        )

    toolchain_urls = _extract_parsed_urls(toolchain_md)
    assert any(
        parsed.scheme == "https"
        and parsed.hostname == "github.com"
        and parsed.path == "/alire-project/GNAT-FSF-builds/releases"
        for parsed in toolchain_urls
    ), (
        "toolchain-sanitizers-testing-and-ci.md must link alire-project/GNAT-FSF-builds releases"
    )

    repo_check_targets = [
        REPO_ROOT / "README.md",
        *sorted((REPO_ROOT / "agents").glob("*.md")),
        *sorted((REPO_ROOT / "skills").glob("*/SKILL.md")),
        REPO_ROOT
        / "skills"
        / "cmake-pro"
        / "references"
        / "packaging_cps_sbom_and_interop.md",
    ]
    stale_gnatprove_tokens = (
        "gnatprove 16.1+",
        "GNATprove 16.1+",
        "gnatprove=16.1.0",
        'gnatprove = "^16.2.0"',
        'gnatprove = "^16.1.0"',
        "gnatprove 16.2+",
        "GNATprove 16.2+",
    )
    for target in repo_check_targets:
        text = target.read_text(encoding="utf-8")
        rel_target = target.relative_to(REPO_ROOT)
        for stale_token in stale_gnatprove_tokens:
            assert stale_token not in text, (
                f"Stale GNATprove bound '{stale_token}' remained in {rel_target}"
            )


@pytest.mark.regression
def test_verify_ada_pro_scopes_gnatformat_and_excludes_external_deps_offline(
    tmp_path: Path,
) -> None:
    """Verify ``verify_ada_pro.sh`` scopes ``gnatformat --check`` via ``--no-subprojects`` offline."""
    crate_dir = tmp_path / "crate"
    _write_synthetic_alire_crate(crate_dir)

    proc, events, tmp_root = _run_verify_script_offline(
        tmp_path / "pass_run", crate_dir
    )
    assert proc.returncode == 0, (
        f"Offline verify_ada_pro.sh failed (exit {proc.returncode}):\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    )
    for marker in EXPECTED_VERIFY_STEP_MARKERS:
        assert marker in proc.stdout, f"Missing {marker!r} in stdout:\n{proc.stdout}"

    fmt_events = [event for event in events if event["kind"] == "gnatformat"]
    assert len(fmt_events) == 2, f"Expected 2 gnatformat calls, got {fmt_events}"
    assert [event["gpr"] for event in fmt_events] == [
        "clean_hub.gpr",
        "clean_hub_tests.gpr",
    ]
    for event in fmt_events:
        _assert_cleaned_under_tmpdir(event["cwd"], tmp_root)
        assert event["has_aunit_dep"] is True
        assert event["args"] == ["-P", event["gpr"], "--no-subprojects", "--check"]
        assert "-U" not in event["args"]
        assert all("aunit" not in str(arg).lower() for arg in event["args"])

    # Confirm first-party formatting defects in root and tests/ still fail Step [1/5].
    for failing_gpr in ("clean_hub.gpr", "clean_hub_tests.gpr"):
        fail_proc, fail_events, fail_tmp = _run_verify_script_offline(
            tmp_path / f"fail_{failing_gpr}",
            crate_dir,
            _OfflineVerifyOptions(fail_gpr=failing_gpr, tmpdir_trailing_slash=True),
        )
        assert fail_proc.returncode != 0, (
            f"Expected Step [1/5] failure when {failing_gpr} has formatting defects"
        )
        assert "==> [1/5]" in fail_proc.stdout
        assert "==> [2/5]" not in fail_proc.stdout
        _assert_cleaned_under_tmpdir(
            next(ev["cwd"] for ev in fail_events if ev["kind"] == "gnatformat"),
            fail_tmp,
        )


@pytest.mark.regression
def test_verify_ada_pro_step4_linux_sanitizer_guards_offline(tmp_path: Path) -> None:
    """Verify Linux scoped 5-rule ``LSAN_OPTIONS`` and ``setarch -R`` TSan guards offline."""
    crate_dir = tmp_path / "crate"
    _write_synthetic_alire_crate(crate_dir)

    linux_proc, linux_events, linux_tmp = _run_verify_script_offline(
        tmp_path / "linux_full",
        crate_dir,
        _OfflineVerifyOptions(
            fake_os=("Linux", "x86_64"),
            allow_setarch=True,
            tmpdir_trailing_slash=True,
        ),
    )
    assert linux_proc.returncode == 0, (
        f"Simulated Linux run failed:\n{linux_proc.stdout}\n{linux_proc.stderr}"
    )

    runners = [ev for ev in linux_events if ev["kind"] == "sanitizer_runner"]
    assert len(runners) == 2
    asan_run, tsan_run = runners
    assert "detect_leaks=1" in asan_run["asan_options"]
    assert "fast_unwind_on_malloc=0" in asan_run["asan_options"]
    assert "halt_on_error=1" in asan_run["asan_options"]
    assert "print_suppressions=0" in asan_run["lsan_options"]
    _assert_cleaned_under_tmpdir(asan_run["lsan_supp_path"], linux_tmp)
    _assert_cleaned_under_tmpdir(
        next(ev["cwd"] for ev in linux_events if ev["kind"] == "gnatformat"),
        linux_tmp,
    )
    assert tuple(asan_run["lsan_supp_rules"]) == EXPECTED_LSAN_SUPPRESSION_RULES
    assert "halt_on_error=1" in tsan_run["tsan_options"]
    assert "second_deadlock_stack=1" in tsan_run["tsan_options"]

    setarch_calls = [ev["args"] for ev in linux_events if ev["kind"] == "setarch"]
    assert ["x86_64", "-R", "true"] in setarch_calls
    assert any(
        call[:2] == ["x86_64", "-R"] and call[2].endswith("synthetic_runner")
        for call in setarch_calls
        if len(call) >= 3
    )

    # Confirm `alr run --skip-build` fallback branch is also wrapped by setarch -R.
    fb_proc, fb_events, fb_tmp = _run_verify_script_offline(
        tmp_path / "linux_skip_build",
        crate_dir,
        _OfflineVerifyOptions(
            fake_os=("Linux", "x86_64"),
            allow_setarch=True,
            emit_runner_bin=False,
        ),
    )
    assert fb_proc.returncode == 0, f"Fallback run failed:\n{fb_proc.stderr}"
    _assert_cleaned_under_tmpdir(
        next(ev["cwd"] for ev in fb_events if ev["kind"] == "run_skip_build"),
        fb_tmp,
    )
    assert any(
        ev["kind"] == "setarch"
        and ev["args"][:4] == ["x86_64", "-R", "alr", "--non-interactive"]
        for ev in fb_events
    )


@pytest.mark.regression
def test_verify_ada_pro_step4_setarch_fallback_and_darwin_offline(
    tmp_path: Path,
) -> None:
    """Verify restricted-container ``setarch`` fallback and macOS ``detect_leaks=0`` offline."""
    crate_dir = tmp_path / "crate"
    _write_synthetic_alire_crate(crate_dir)

    no_sa_proc, no_sa_events, no_sa_tmp = _run_verify_script_offline(
        tmp_path / "linux_no_setarch",
        crate_dir,
        _OfflineVerifyOptions(fake_os=("Linux", "x86_64"), allow_setarch=False),
    )
    assert no_sa_proc.returncode == 0, f"No-setarch run failed:\n{no_sa_proc.stderr}"
    no_sa_runners = [ev for ev in no_sa_events if ev["kind"] == "sanitizer_runner"]
    assert len(no_sa_runners) == 2
    _assert_cleaned_under_tmpdir(no_sa_runners[0]["cwd"], no_sa_tmp)
    assert "halt_on_error=1" in no_sa_runners[1]["tsan_options"]

    darwin_proc, darwin_events, darwin_tmp = _run_verify_script_offline(
        tmp_path / "darwin",
        crate_dir,
        _OfflineVerifyOptions(
            fake_os=("Darwin", "arm64"),
            tmpdir_trailing_slash=True,
        ),
    )
    assert darwin_proc.returncode == 0, f"Darwin run failed:\n{darwin_proc.stderr}"
    darwin_runners = [ev for ev in darwin_events if ev["kind"] == "sanitizer_runner"]
    assert len(darwin_runners) == 1
    _assert_cleaned_under_tmpdir(darwin_runners[0]["cwd"], darwin_tmp)
    assert "detect_leaks=0" in darwin_runners[0]["asan_options"]
    assert "detect_leaks=1" not in darwin_runners[0]["asan_options"]
    assert not darwin_runners[0]["lsan_options"]


@pytest.mark.regression
def test_ada_pro_gnatformat_and_sanitizer_docs_aligned() -> None:
    """Verify ``verify_ada_pro.sh``, ``SKILL.md``, toolchain reference, and verifier use scoped ``gnatformat``."""
    toolchain_md = REFERENCES_DIR / "toolchain-sanitizers-testing-and-ci.md"
    checked_targets = (
        VERIFY_SCRIPT_PATH,
        SKILL_MD_PATH,
        toolchain_md,
        ADA_IDIOM_VERIFIER_PATH,
    )
    matched_commands = 0
    for target in checked_targets:
        content = target.read_text(encoding="utf-8")
        rel_path = target.relative_to(REPO_ROOT)
        for line_no, line in enumerate(content.splitlines(), start=1):
            if GNATFORMAT_PROJECT_CHECK_RE.search(line):
                matched_commands += 1
                assert "--no-subprojects" in line, (
                    f"Unscoped gnatformat -P ... --check found at {rel_path}:{line_no}: {line.strip()}"
                )

    assert matched_commands >= 4

    toolchain_text = toolchain_md.read_text(encoding="utf-8")
    for required_doc_token in (
        "gnatformat -P <crate>.gpr --no-subprojects --check",
        "fast_unwind_on_malloc=0",
        "LSAN_OPTIONS",
        'setarch "$(uname -m)" -R',
    ):
        assert required_doc_token in toolchain_text, (
            f"Missing required Issue #78 guidance token {required_doc_token!r} in {toolchain_md.name}"
        )


@pytest.mark.e2e
def test_ada_pro_verify_script_executes_when_alr_present() -> None:
    """Execute ``skills/ada-pro/scripts/verify_ada_pro.sh`` end-to-end when ``alr`` is available."""
    alr_env = _alr_env_if_available()
    if alr_env is None:
        pytest.skip(
            "Skipping live Ada 2022 crate verification: 'alr' is not available on PATH"
        )

    assert VERIFY_SCRIPT_PATH.is_file(), "Missing verify_ada_pro.sh"
    result = subprocess.run(
        [str(VERIFY_SCRIPT_PATH)],
        env=alr_env,
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, (
        f"verify_ada_pro.sh failed (exit {result.returncode}):\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )
    for expected_marker in EXPECTED_VERIFY_STEP_MARKERS:
        assert expected_marker in result.stdout, (
            f"Missing expected gate marker {expected_marker!r} in verify_ada_pro.sh stdout:\n"
            f"{result.stdout}"
        )
    assert "-XSANITIZER_MODE=asan_ubsan" in result.stdout
    if sys.platform == "linux":
        assert "-XSANITIZER_MODE=tsan" in result.stdout
