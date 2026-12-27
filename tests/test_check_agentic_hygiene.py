"""Comprehensive unit tests for pure-stdlib scripts/ci/check_agentic_hygiene.py."""

import json
import time
from pathlib import Path

import pytest

from scripts.ci.check_agentic_hygiene import (
    HygieneCode,
    Profile,
    ScanScope,
    Severity,
    main,
    parse_frontmatter,
    run_hygiene_check,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_clean_repo(
    root: Path,
    *,
    agents_body: str | None = None,
    with_rules: bool = True,
    scan_scope: list[str] | None = None,
    pyproject_extra: str = "",
) -> None:
    """Create a minimal compliant repository layout for hygiene tests."""
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "architecture.md").write_text("# Architecture\n", encoding="utf-8")

    (root / "pixi.toml").write_text(
        '[workspace]\nname = "demo"\n\n[tasks]\nlint = "ruff check"\ntest = "pytest"\n',
        encoding="utf-8",
    )

    if with_rules:
        rules_dir = root / ".agents" / "rules"
        rules_dir.mkdir(parents=True, exist_ok=True)
        (rules_dir / "python.md").write_text(
            '---\ntrigger: glob\nglobs: "*.py, **/*.py"\n---\n# Python Rules\n\nFollow ISO C++23 and PEP 649.\n',
            encoding="utf-8",
        )

    default_body = (
        "# Demo Agent Instructions\n\n"
        "- Run `pixi run lint` and `pixi run test`.\n"
        "- See `docs/architecture.md`.\n"
        + ("- Rules: `python.md` (`glob`).\n" if with_rules else "")
    )
    (root / "AGENTS.md").write_text(
        agents_body if agents_body is not None else default_body,
        encoding="utf-8",
    )

    scope_list = scan_scope if scan_scope is not None else ["root", "rules"]
    scope_toml = ", ".join(f'"{item}"' for item in scope_list)
    pyproject_content = (
        '[project]\nname = "demo"\nversion = "0.1.0"\n\n'
        "[tool.agentic-hygiene]\n"
        'profile = "repo"\n'
        f"scan_scope = [{scope_toml}]\n"
        f"{pyproject_extra}"
    )
    (root / "pyproject.toml").write_text(pyproject_content, encoding="utf-8")


# ---------------------------------------------------------------------------
# Live Repository Integration & Performance
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_live_mimir_repository_passes_strict_and_fast() -> None:
    """Current mimir-agent-kit repository passes strict hygiene cleanly and within CI budgets."""
    fast_start = time.perf_counter()
    fast_report = run_hygiene_check(
        REPO_ROOT,
        strict=True,
        scope_override=(ScanScope.ROOT.value, ScanScope.RULES.value),
    )
    fast_elapsed_ms = (time.perf_counter() - fast_start) * 1000.0

    assert fast_report.passed, fast_report.format_text()
    assert fast_report.profile is Profile.PLUGIN
    assert fast_report.error_count == 0
    assert fast_report.warning_count == 0
    assert fast_elapsed_ms < 100.0, (
        f"Root+rules hygiene check took {fast_elapsed_ms:.2f} ms (>= 100 ms)"
    )

    full_start = time.perf_counter()
    report = run_hygiene_check(REPO_ROOT, strict=True)
    full_elapsed_ms = (time.perf_counter() - full_start) * 1000.0

    assert report.passed, report.format_text()
    assert report.profile is Profile.PLUGIN
    assert report.error_count == 0
    assert report.warning_count == 0
    assert full_elapsed_ms < 1000.0, (
        f"Full 5-scope hygiene check took {full_elapsed_ms:.2f} ms (>= 1000 ms)"
    )


@pytest.mark.unit
def test_cli_text_and_json_formats(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI supports --repo, --format text|json, and --strict cleanly."""
    _write_clean_repo(tmp_path)

    rc_text = main(["--repo", str(tmp_path), "--format", "text", "--strict"])
    out_text = capsys.readouterr()
    assert rc_text == 0
    assert "[PASS]" in out_text.out

    rc_json = main(["--repo", str(tmp_path), "--format", "json", "--strict"])
    out_json = capsys.readouterr()
    assert rc_json == 0
    payload = json.loads(out_json.out)
    assert payload["passed"] is True
    assert payload["errorCount"] == 0
    assert payload["warningCount"] == 0


# ---------------------------------------------------------------------------
# EVG001 - EVG004 Positive Triggers & Non-Trigger Regression Fixtures
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "line",
    [
        "Requires Antigravity 2.34.0+ for full MCP support.",
        "Antigravity App 2.34.0+ enables plugins.",
        "Google Antigravity 2.40 is installed.",
        "Use `agy` CLI 1.6.1+ on Linux.",
        "AntiGravity 2.29.0 specification.",
    ],
)
def test_evg001_flags_antigravity_and_agy_version_pins(
    tmp_path: Path, line: str
) -> None:
    """EVG001 flags hardcoded Antigravity and agy CLI version pins."""
    _write_clean_repo(tmp_path, agents_body=f"# Demo\n\n{line}\n", with_rules=False)
    report = run_hygiene_check(tmp_path, strict=True)
    assert any(f.code is HygieneCode.EVG001 for f in report.findings)


@pytest.mark.unit
@pytest.mark.parametrize(
    "line",
    [
        "Route planning to Gemini 4 (Neon / Carbon).",
        "Use gemini-4-argon for fast tasks.",
        "Default to gemini-4-carbon-high for analysis.",
        "Avoid Gemini 4 Hydrogen / Neon mismatches.",
        "Escalate to Carbon High or Neon XHigh.",
        "Orchestrator (Carbon) coordinates workers.",
        "Legacy gemini-3.5-flash-lite is retired.",
        "Do not pin claude-3.5-sonnet or gpt-4o.",
    ],
)
def test_evg002_flags_model_ids_codenames_and_shorthands(
    tmp_path: Path, line: str
) -> None:
    """EVG002 flags explicit LLM model IDs, codenames, parentheticals, and tier shorthands."""
    _write_clean_repo(tmp_path, agents_body=f"# Demo\n\n{line}\n", with_rules=False)
    report = run_hygiene_check(tmp_path, strict=True)
    assert any(f.code is HygieneCode.EVG002 for f in report.findings)


@pytest.mark.unit
@pytest.mark.parametrize(
    "safe_line",
    [
        "Optimize kernels for ARM NEON high throughput on Armv9.",
        "Arm NEON High-bandwidth vector loads improve latency.",
        "Model carbon high-temperature alloy ablation accurately.",
        "Optimized for Google Antigravity and latest Gemini 4 models.",
        "Use neon lighting diagnostics only in simulation.",
    ],
)
def test_evg002_no_false_positives_on_arm_neon_or_materials_prose(
    tmp_path: Path, safe_line: str
) -> None:
    """EVG002 must not trigger on ARM NEON, lowercase physics prose, or evergreen Gemini 4 phrasing."""
    _write_clean_repo(
        tmp_path, agents_body=f"# Demo\n\n{safe_line}\n", with_rules=False
    )
    report = run_hygiene_check(tmp_path, strict=True)
    assert not any(
        f.code in {HygieneCode.EVG001, HygieneCode.EVG002} for f in report.findings
    ), report.format_text()


@pytest.mark.unit
@pytest.mark.parametrize(
    "line",
    [
        "Requires NVIDIA driver 620.85.02 on workstation.",
        "Configure CMake 4.5+ presets.",
        "Build with Clang 23.1+ or clang++ 23.1.",
        "Follow /cpp-pro v3 coding guidelines.",
        "Run Python 3.15 or Python >=3.14.",
        "Pin requires-pixi = '>=0.85.0' here.",
        "Use Marimo 0.25.2+ and PyMC 6.4+ and ArviZ 1.0+.",
        "Verify with gnatprove ^16.2.0 and Google ADK 2.0.",
    ],
)
def test_evg003_flags_volatile_tool_driver_and_skill_pins(
    tmp_path: Path, line: str
) -> None:
    """EVG003 flags volatile minor/patch tool, package, skill-version, and GPU driver pins."""
    _write_clean_repo(tmp_path, agents_body=f"# Demo\n\n{line}\n", with_rules=False)
    report = run_hygiene_check(tmp_path, strict=True)
    assert any(f.code is HygieneCode.EVG003 for f in report.findings)


@pytest.mark.unit
def test_evg003_allows_stable_language_and_platform_standards(tmp_path: Path) -> None:
    """EVG003 permits stable standards (ISO C23, C++23, SPARK Ada 2022, Rust Edition 2024, PEP 649, MathJax 4)."""
    body = (
        "# Standards\n\n"
        "- Target ISO C23, ISO C++23, SPARK Ada 2022, Rust Edition 2024, PEP 649, and MathJax 4.\n"
        "- Defer tool versions to `pixi.toml` and `pyproject.toml`.\n"
    )
    _write_clean_repo(tmp_path, agents_body=body, with_rules=False)
    report = run_hygiene_check(tmp_path, strict=True)
    assert report.passed, report.format_text()


@pytest.mark.unit
@pytest.mark.parametrize(
    "line",
    [
        "Inline include `@docs/architecture.md` here.",
        "Legacy include @[Architecture](docs/architecture.md).",
        "Invoke @[skills/cpp-pro] directly.",
        "Check `.agents/teamwork/` and `.agents/subagents/` and `.agents/workflows/`.",
        "Emit teamwork_preview_status and BRIEFING.md / DISPATCH.md.",
        "Call view_file, write_to_file, replace_file_content, or run_terminal_command.",
    ],
)
def test_evg004_flags_deprecated_syntax_dirs_and_retired_tools(
    tmp_path: Path, line: str
) -> None:
    """EVG004 catches deprecated inline includes, directories, and retired tool names."""
    _write_clean_repo(tmp_path, agents_body=f"# Demo\n\n{line}\n", with_rules=False)
    report = run_hygiene_check(tmp_path, strict=True)
    assert any(f.code is HygieneCode.EVG004 for f in report.findings)


@pytest.mark.unit
def test_evg004_allows_swarm_mentions_and_python_decorators(tmp_path: Path) -> None:
    """EVG004 does not false-positive on `@coordinator` or `@override` backticks."""
    body = "# Demo\n\nPost results to `@coordinator` and use `@override` in Python.\n"
    _write_clean_repo(tmp_path, agents_body=body, with_rules=False)
    report = run_hygiene_check(tmp_path, strict=True)
    assert not any(f.code is HygieneCode.EVG004 for f in report.findings)


# ---------------------------------------------------------------------------
# RUL001 - RUL009 Structural, Frontmatter, Budget, Path, Task & Index Rules
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_rul001_and_rul002_plugin_root_ban_frontmatter_and_bom(tmp_path: Path) -> None:
    """RUL001 bans root AGENTS.md in plugins; RUL002 bans frontmatter and UTF-8 BOM."""
    (tmp_path / "plugin.json").write_text('{"name": "demo-plugin"}\n', encoding="utf-8")
    (tmp_path / "AGENTS.md").write_text("# Wrong Root\n", encoding="utf-8")
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (rules_dir / "AGENTS.md").write_bytes(
        b"\xef\xbb\xbf---\ntrigger: always_on\n---\n# Bad Plugin Rule\n"
    )

    report = run_hygiene_check(tmp_path, strict=True)
    codes = {f.code for f in report.findings}
    assert HygieneCode.RUL001 in codes
    assert HygieneCode.RUL002 in codes


@pytest.mark.unit
def test_rul003_rul005_rul006_rule_triggers_globs_and_model_decision(
    tmp_path: Path,
) -> None:
    """Enforce strict snake_case triggers (RUL003), workspace always_on ban (RUL005), and globs/description contracts (RUL006)."""
    _write_clean_repo(
        tmp_path,
        agents_body=(
            "# Demo\n\nIndex: `legacy.md`, `always.md`, `braces.md`, `list_glob.md`, `no_neg.md`.\n"
        ),
        with_rules=False,
    )
    rules_dir = tmp_path / ".agents" / "rules"
    rules_dir.mkdir(parents=True)
    (rules_dir / "legacy.md").write_text(
        "---\ntrigger: ALWAYS_ON\n---\n# Legacy\n", encoding="utf-8"
    )
    (rules_dir / "always.md").write_text(
        "---\ntrigger: always_on\n---\n# Workspace always_on\n", encoding="utf-8"
    )
    (rules_dir / "braces.md").write_text(
        '---\ntrigger: glob\nglobs: "src/**/*.{c,h}"\n---\n# Braces\n',
        encoding="utf-8",
    )
    (rules_dir / "list_glob.md").write_text(
        "---\ntrigger: glob\nglobs:\n  - '*.py'\n---\n# YAML list\n",
        encoding="utf-8",
    )
    (rules_dir / "no_neg.md").write_text(
        '---\ntrigger: model_decision\ndescription: "Use for docs editing."\n---\n# Missing negative\n',
        encoding="utf-8",
    )

    report = run_hygiene_check(tmp_path, strict=True)
    codes = {f.code for f in report.findings}
    assert HygieneCode.RUL003 in codes
    assert HygieneCode.RUL005 in codes
    assert HygieneCode.RUL006 in codes
    rul006_count = sum(1 for f in report.findings if f.code is HygieneCode.RUL006)
    assert rul006_count == 3


@pytest.mark.unit
def test_rul004_size_warnings_and_hard_caps(tmp_path: Path) -> None:
    """RUL004 emits WARNING above target_root_bytes (6500 B) and ERROR at >= 10000 B."""
    _write_clean_repo(
        tmp_path,
        agents_body="# Demo\n\n" + ("a" * 7_000) + "\n",
        with_rules=False,
    )
    non_strict = run_hygiene_check(tmp_path, strict=False)
    strict = run_hygiene_check(tmp_path, strict=True)
    assert non_strict.passed is True
    assert non_strict.warning_count == 1
    assert strict.passed is False
    assert strict.findings[0].code is HygieneCode.RUL004
    assert strict.findings[0].severity is Severity.WARNING

    (tmp_path / "AGENTS.md").write_text(
        "# Demo\n\n" + ("a" * 10_500) + "\n", encoding="utf-8"
    )
    hard_fail = run_hygiene_check(tmp_path, strict=False)
    assert hard_fail.passed is False
    assert hard_fail.error_count == 1


@pytest.mark.unit
def test_rul007_nested_agents_gemini_md_and_nested_rules_dir(tmp_path: Path) -> None:
    """RUL007 flags dead nested subdir/AGENTS.md, dual GEMINI.md, and nested rule subdirs."""
    _write_clean_repo(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "AGENTS.md").write_text("# Dead nested\n", encoding="utf-8")
    (tmp_path / "GEMINI.md").write_text("# Duplicate\n", encoding="utf-8")
    nested_rules = tmp_path / ".agents" / "rules" / "sub"
    nested_rules.mkdir()
    (nested_rules / "deep.md").write_text("# Deep\n", encoding="utf-8")

    report = run_hygiene_check(tmp_path, strict=True)
    rul007 = [f for f in report.findings if f.code is HygieneCode.RUL007]
    assert len(rul007) == 3


@pytest.mark.unit
def test_rul008_and_rul009_live_paths_pixi_tasks_rule_index_and_required_tokens(
    tmp_path: Path,
) -> None:
    """RUL008 catches missing repo paths and unknown pixi tasks; RUL009 catches missing index entries and required tokens."""
    _write_clean_repo(
        tmp_path,
        agents_body=(
            "# Demo\n\n"
            "- Run `pixi run nonexistent-task`.\n"
            "- See `docs/missing.md` and [Spec](docs/also-missing.md).\n"
        ),
        with_rules=True,
        pyproject_extra='required_tokens = ["MUST_APPEAR_TOKEN"]\n',
    )

    report = run_hygiene_check(tmp_path, strict=True)
    rul008 = [f for f in report.findings if f.code is HygieneCode.RUL008]
    rul009 = [f for f in report.findings if f.code is HygieneCode.RUL009]
    assert len(rul008) == 3
    assert len(rul009) == 2


@pytest.mark.unit
def test_downstream_profiles_no_rules_dir_and_uv_plugin(tmp_path: Path) -> None:
    """Works cleanly on repos without .agents/rules/ (halos-practice-labs) and uv plugins without pixi.toml (halos-sys-dojo)."""
    # 1. Repo without .agents/rules/
    labs = tmp_path / "labs"
    labs.mkdir()
    _write_clean_repo(labs, with_rules=False)
    assert run_hygiene_check(labs, strict=True).passed is True

    # 2. Pure uv plugin without pixi.toml
    dojo = tmp_path / "dojo"
    dojo.mkdir()
    (dojo / "plugin.json").write_text('{"name": "halos-sys-dojo"}\n', encoding="utf-8")
    (dojo / "pyproject.toml").write_text(
        '[tool.agentic-hygiene]\nprofile = "plugin"\nscan_scope = ["root", "rules"]\n',
        encoding="utf-8",
    )
    (dojo / "rules").mkdir()
    (dojo / "rules" / "AGENTS.md").write_text(
        "# Halos Dojo\n\nRun `uv run pytest`.\n", encoding="utf-8"
    )
    (dojo / "rules" / "spark-safety.md").write_text(
        '---\ntrigger: glob\nglobs: "*.ads, *.adb"\n---\n# SPARK\n',
        encoding="utf-8",
    )
    assert run_hygiene_check(dojo, strict=True).passed is True


# ---------------------------------------------------------------------------
# Stage 2 Scopes: AGT001-AGT005, HOK001-HOK007, Skills, and SEC001
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_agents_scope_agt001_through_agt005(tmp_path: Path) -> None:
    """Agents scope catches legacy .agents/subagents/, bad model/tools/policy, and deprecated keys."""
    _write_clean_repo(
        tmp_path,
        scan_scope=["root", "rules", "agents"],
    )
    (tmp_path / ".agents" / "subagents").mkdir(parents=True)
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "bad-agent.md").write_text(
        "---\n"
        "name: wrong-name\n"
        "description: Too short\n"
        "model: gemini-4-argon\n"
        "thinking_level: high\n"
        "commandExecutionPolicy: yolo\n"
        "tools:\n"
        "  - view_file\n"
        "  - read_file\n"
        "---\n"
        "# Bad Agent\n",
        encoding="utf-8",
    )

    report = run_hygiene_check(tmp_path, strict=True)
    codes = {f.code for f in report.findings}
    assert {
        HygieneCode.AGT001,
        HygieneCode.AGT002,
        HygieneCode.AGT003,
        HygieneCode.AGT004,
        HygieneCode.AGT005,
        HygieneCode.EVG002,
        HygieneCode.EVG004,
    }.issubset(codes)


@pytest.mark.unit
def test_hooks_scope_hok001_through_hok007_and_sec001(tmp_path: Path) -> None:
    """Hooks scope validates event names, retired matchers, oversized inline python -c, missing scripts, and PreToolUse decision enum; SEC001 catches host home paths."""
    _write_clean_repo(
        tmp_path,
        agents_body=(
            "# Demo\n\n"
            "- Never leak /home/alice/secret or /Users/bob/work.\n"
            "- Rules: `python.md`.\n"
        ),
        scan_scope=["root", "rules", "hooks"],
    )
    scripts_dir = tmp_path / ".agents" / "scripts"
    scripts_dir.mkdir(parents=True)
    bad_hook_script = scripts_dir / "guard.py"
    bad_hook_script.write_text(
        '#!/usr/bin/env python3\nRESULT = {"decision": "allow_forever"}\n',
        encoding="utf-8",
    )
    bad_hook_script.chmod(0o755)

    long_inline = "python3 -c '" + ("x = 1; " * 40) + "'"
    hooks_cfg = {
        "guard": {
            "enabled": True,
            "InvalidEvent": [{"command": "true"}],
            "PreToolUse": [
                {
                    "matcher": "write_to_file|run_command",
                    "hooks": [
                        {"command": long_inline, "timeout": 0},
                        {
                            "command": "python3 .agents/scripts/guard.py",
                            "timeout": 5,
                        },
                        {
                            "command": "python3 .agents/scripts/missing.py",
                            "timeout": 5,
                        },
                    ],
                }
            ],
        }
    }
    (tmp_path / ".agents" / "hooks.json").write_text(
        json.dumps(hooks_cfg, indent=2), encoding="utf-8"
    )

    report = run_hygiene_check(tmp_path, strict=True)
    codes = {f.code for f in report.findings}
    assert {
        HygieneCode.HOK002,
        HygieneCode.HOK003,
        HygieneCode.HOK005,
        HygieneCode.HOK006,
        HygieneCode.HOK007,
        HygieneCode.SEC001,
    }.issubset(codes)


@pytest.mark.unit
def test_frontmatter_parser_handles_nested_mappings_lists_and_block_scalars() -> None:
    """Built-in pure-stdlib frontmatter parser handles scalars, lists, mappings, and folded blocks."""
    text = (
        "---\n"
        "name: demo-agent\n"
        "description: >\n"
        "  Read-only verifier.\n"
        "  Don't use for edits.\n"
        "subagent: true\n"
        "maxSteps: 10\n"
        "tools:\n"
        "  - read_file\n"
        "  - run_command\n"
        "metadata:\n"
        "  publisher: demo\n"
        "---\n"
        "# Body\n"
    )
    parsed = parse_frontmatter(text)
    assert parsed.data["name"] == "demo-agent"
    assert parsed.data["description"] == "Read-only verifier. Don't use for edits."
    assert parsed.data["subagent"] is True
    assert parsed.data["maxSteps"] == 10
    assert parsed.data["tools"] == ["read_file", "run_command"]
    assert parsed.data["metadata"] == {"publisher": "demo"}
    assert parsed.body.strip() == "# Body"


@pytest.mark.unit
def test_stage2_full_scope_passes_clean_and_flags_legacy_workflows(
    tmp_path: Path,
) -> None:
    """Full Stage 2 scope validates clean agents/skills/hooks and rejects legacy .agents/workflows/."""
    _write_clean_repo(
        tmp_path,
        scan_scope=["root", "rules", "agents", "skills", "hooks"],
    )
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "verifier.md").write_text(
        "---\n"
        "name: verifier\n"
        "description: Read-only verifier checking repo invariants. Don't use for edits.\n"
        "mainAgent: false\n"
        "subagent: true\n"
        "model: inherit\n"
        "commandExecutionPolicy: sandbox\n"
        "tools:\n"
        "  - read_file\n"
        "  - run_command\n"
        "---\n"
        "# Verifier\n",
        encoding="utf-8",
    )
    skill_dir = tmp_path / ".agents" / "skills" / "clean-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: clean-skill\ndescription: Clean evergreen skill instructions.\n---\n# Clean Skill\n",
        encoding="utf-8",
    )
    scripts_dir = tmp_path / ".agents" / "scripts"
    scripts_dir.mkdir(parents=True)
    hook_script = scripts_dir / "git_guard.py"
    hook_script.write_text(
        '#!/usr/bin/env python3\nOUT = {"decision": "force_ask"}\n',
        encoding="utf-8",
    )
    hook_script.chmod(0o755)
    (tmp_path / ".agents" / "hooks.json").write_text(
        json.dumps(
            {
                "git-guard": {
                    "enabled": True,
                    "PreToolUse": [
                        {
                            "matcher": "run_command|call_mcp_tool",
                            "hooks": [
                                {
                                    "command": "python3 .agents/scripts/git_guard.py",
                                    "timeout": 10,
                                }
                            ],
                        }
                    ],
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    clean_report = run_hygiene_check(tmp_path, strict=True)
    assert clean_report.passed, clean_report.format_text()

    (tmp_path / ".agents" / "workflows").mkdir()
    dirty_report = run_hygiene_check(tmp_path, strict=True)
    assert not dirty_report.passed
    assert any(f.code is HygieneCode.EVG004 for f in dirty_report.findings)


@pytest.mark.unit
def test_cli_returns_nonzero_on_invalid_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI emits stderr diagnostic and exits 1 on invalid [tool.agentic-hygiene] config."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.agentic-hygiene]\nprofile = "unknown-profile"\n',
        encoding="utf-8",
    )
    rc = main(["--repo", str(tmp_path)])
    captured = capsys.readouterr()
    assert rc == 1
    assert "[ERROR]" in captured.err


# ---------------------------------------------------------------------------
# Regression Tests for Downstream Fleet Compatibility
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_hok006_resolves_agents_hooks_json_relative_to_agents_dir(
    tmp_path: Path,
) -> None:
    """HOK006 resolves `./scripts/...` inside `.agents/hooks.json` relative to `.agents/`."""
    _write_clean_repo(
        tmp_path,
        scan_scope=["root", "rules", "hooks"],
    )
    scripts_dir = tmp_path / ".agents" / "scripts"
    scripts_dir.mkdir(parents=True)
    gate_script = scripts_dir / "pre_tool_safety_gate.py"
    gate_script.write_text(
        '#!/usr/bin/env python3\nDECISION = {"decision": "deny"}\n',
        encoding="utf-8",
    )
    gate_script.chmod(0o755)
    (tmp_path / ".agents" / "hooks.json").write_text(
        json.dumps(
            {
                "safety-gate": {
                    "enabled": True,
                    "PreToolUse": [
                        {
                            "matcher": "run_command",
                            "hooks": [
                                {
                                    "command": "python3 ./scripts/pre_tool_safety_gate.py",
                                    "timeout": 10,
                                }
                            ],
                        }
                    ],
                }
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    report = run_hygiene_check(tmp_path, strict=True)
    assert report.passed, report.format_text()


@pytest.mark.unit
def test_rul008_allows_prose_punctuation_dvc_and_pixi_dependencies(
    tmp_path: Path,
) -> None:
    """RUL008 handles trailing punctuation on pixi tasks, `pixi run dvc`, and pixi manifest deps."""
    _write_clean_repo(
        tmp_path,
        agents_body=(
            "# Demo\n\n"
            "- Run pixi run lint, or pixi run test.\n"
            "- Pull data with `pixi run dvc pull` or `pixi run quarto render`.\n"
            "- See `docs/architecture.md` and `python.md`.\n"
        ),
    )
    (tmp_path / "pixi.toml").write_text(
        '[workspace]\nname = "demo"\n\n'
        '[dependencies]\nquarto = ">=1.6.0"\n\n'
        '[tasks]\nlint = "ruff check"\ntest = "pytest"\n',
        encoding="utf-8",
    )

    report = run_hygiene_check(tmp_path, strict=True)
    assert report.passed, report.format_text()


@pytest.mark.unit
def test_rul008_skips_gitignore_negations_placeholders_system_headers_and_plugins(
    tmp_path: Path,
) -> None:
    """RUL008 avoids false positives on `!/...`, `path/to/...`, C headers, and cross-plugin refs."""
    _write_clean_repo(
        tmp_path,
        agents_body=(
            "# Demo\n\n"
            "- Negated ignore: `!/papers/manifest.json`.\n"
            "- Example module: `path/to/mod.py`, `foo/bar.py`, `example/demo.md`.\n"
            "- POSIX headers: `sys/mman.h`, `linux/perf_event.h`, `arpa/inet.h`.\n"
            "- Cross-plugin refs: `mimir-agent-kit/rules/spark-safety.md`, `halos-sys-dojo/rules/c23-abi.md`.\n"
            "- Rules: `python.md`.\n"
        ),
    )

    report = run_hygiene_check(tmp_path, strict=True)
    assert report.passed, report.format_text()


@pytest.mark.unit
def test_frontmatter_parser_folds_multiline_wrapped_unquoted_scalars() -> None:
    """Built-in frontmatter parser folds multi-line wrapped unquoted YAML scalars cleanly."""
    text = (
        "---\n"
        "trigger: model_decision\n"
        "description: Apply to physics docs\n"
        "  and math verification.\n"
        "  Don't use for CLI scripts.\n"
        "---\n"
        "# Physics Rule\n"
    )
    parsed = parse_frontmatter(text)
    assert parsed.data["trigger"] == "model_decision"
    assert (
        parsed.data["description"]
        == "Apply to physics docs and math verification. Don't use for CLI scripts."
    )


@pytest.mark.unit
def test_plugin_profile_honors_target_root_bytes_warning(tmp_path: Path) -> None:
    """Profile.PLUGIN emits WARNING when target_root_bytes < size <= max_root_bytes."""
    (tmp_path / "plugin.json").write_text('{"name": "demo-plugin"}\n', encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        "[tool.agentic-hygiene]\n"
        'profile = "plugin"\n'
        'scan_scope = ["root", "rules"]\n'
        "target_root_bytes = 3000\n"
        "max_root_bytes = 3300\n",
        encoding="utf-8",
    )
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (rules_dir / "AGENTS.md").write_text(
        "# Plugin\n\n" + ("a" * 3_100) + "\n", encoding="utf-8"
    )

    non_strict = run_hygiene_check(tmp_path, strict=False)
    strict = run_hygiene_check(tmp_path, strict=True)
    assert non_strict.passed is True
    assert non_strict.warning_count == 1
    assert strict.passed is False
    assert strict.findings[0].code is HygieneCode.RUL004
    assert strict.findings[0].severity is Severity.WARNING

    (rules_dir / "AGENTS.md").write_text(
        "# Plugin\n\n" + ("a" * 3_350) + "\n", encoding="utf-8"
    )
    hard_fail = run_hygiene_check(tmp_path, strict=False)
    assert hard_fail.passed is False
    assert hard_fail.error_count == 1


@pytest.mark.unit
def test_rul008_allows_rfc3986_uri_schemes_and_backticked_markdown_links(
    tmp_path: Path,
) -> None:
    """RUL008 exempts RFC 3986 URI schemes (`customization://`, `conversation://`, `file://`) and inline-code links."""
    _write_clean_repo(
        tmp_path,
        agents_body=(
            "# Demo\n\n"
            "- Deep link: [halos-sys-dojo](customization://halos-sys-dojo) and "
            "[thread](conversation://abc-123) and [local](file:///tmp/demo).\n"
            "- Inline code example: `[halos-sys-dojo](customization://halos-sys-dojo)` "
            "and `[example](nonexistent/example.md)`.\n"
            "- Rules: `python.md`.\n"
        ),
    )

    report = run_hygiene_check(tmp_path, strict=True)
    assert report.passed, report.format_text()


@pytest.mark.unit
@pytest.mark.parametrize("policy", ["off", "eager", "sandbox", "auto"])
def test_agt005_accepts_off_and_canonical_command_policies(
    tmp_path: Path, policy: str
) -> None:
    """AGT005 accepts read-only 'off' and all canonical Antigravity command execution policies."""
    _write_clean_repo(tmp_path, scan_scope=["root", "rules", "agents"])
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "fusa-auditor.md").write_text(
        "---\n"
        "name: fusa-auditor\n"
        "description: Read-only safety assessor. Don't use for file edits.\n"
        "mainAgent: false\n"
        "subagent: true\n"
        "model: pro\n"
        f'commandExecutionPolicy: "{policy}"\n'
        "tools:\n"
        "  - read_file\n"
        "  - send_message\n"
        "---\n"
        "# Auditor\n",
        encoding="utf-8",
    )

    report = run_hygiene_check(tmp_path, strict=True)
    assert report.passed, report.format_text()


@pytest.mark.unit
def test_sec001_exempts_ellipsis_placeholders_but_catches_real_usernames(
    tmp_path: Path,
) -> None:
    """SEC001 ignores literal /Users/... and /home/... placeholders while flagging real usernames."""
    _write_clean_repo(
        tmp_path,
        agents_body=(
            "# Portability\n\n"
            "- Never hardcode `/Users/...` or `/home/...` or `/Users/.../project`.\n"
        ),
        with_rules=False,
    )
    clean_report = run_hygiene_check(tmp_path, strict=True)
    assert clean_report.passed, clean_report.format_text()

    # Construct real username examples dynamically so repo-wide secret hygiene scans stay clean.
    leaked_macos = "/Users/" + "jamie" + "-lapointe/dev"
    leaked_linux = "/home/" + "alice/workspace"
    (tmp_path / "AGENTS.md").write_text(
        f"# Leaked\n\n- Bad paths: `{leaked_macos}` and `{leaked_linux}`.\n",
        encoding="utf-8",
    )
    dirty_report = run_hygiene_check(tmp_path, strict=True)
    sec_findings = [f for f in dirty_report.findings if f.code is HygieneCode.SEC001]
    assert len(sec_findings) == 1
    assert not dirty_report.passed

    # Also verify each leaked path triggers independently.
    for leaked in (leaked_macos, leaked_linux):
        (tmp_path / "AGENTS.md").write_text(f"# Leaked\n\n{leaked}\n", encoding="utf-8")
        single_report = run_hygiene_check(tmp_path, strict=True)
        assert any(f.code is HygieneCode.SEC001 for f in single_report.findings)


@pytest.mark.unit
def test_evg003_scopes_defaults_to_all_scan_scopes_and_supports_override(
    tmp_path: Path,
) -> None:
    """evg003_scopes defaults to all active scan_scope entries and restricts only EVG003 when set."""
    _write_clean_repo(
        tmp_path,
        scan_scope=["root", "rules", "agents", "skills", "hooks"],
    )
    skill_dir = tmp_path / ".agents" / "skills" / "lang-pack"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: lang-pack\n"
        "description: Language pack skill pinning Rust 1.99.1+ and Python 3.15.\n"
        "---\n"
        "# Lang Pack\n\nTargets Rust 1.99.1+ and Python 3.15.\n",
        encoding="utf-8",
    )

    # 1. Default (evg003_scopes omitted): EVG003 fires inside skills/.
    default_report = run_hygiene_check(tmp_path, strict=True)
    assert any(f.code is HygieneCode.EVG003 for f in default_report.findings)

    # 2. Restrict evg003_scopes to ["root", "rules"]: skills EVG003 allowed,
    #    while EVG001/EVG002/EVG004/SEC001 are still enforced in skills/ and EVG003 in root/rules.
    _write_clean_repo(
        tmp_path,
        scan_scope=["root", "rules", "agents", "skills", "hooks"],
        pyproject_extra='evg003_scopes = ["root", "rules"]\n',
    )
    scoped_clean = run_hygiene_check(tmp_path, strict=True)
    assert scoped_clean.passed, scoped_clean.format_text()

    # EVG001/EVG002/EVG004 still fail in skills/ even when evg003_scopes excludes skills.
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: lang-pack\n"
        "description: Language pack skill with stale Antigravity pin.\n"
        "---\n"
        "# Lang Pack\n\nRequires Antigravity 2.34.0+, Gemini 4 Carbon, and replace_file_content.\n",
        encoding="utf-8",
    )
    scoped_dirty = run_hygiene_check(tmp_path, strict=True)
    codes = {f.code for f in scoped_dirty.findings}
    assert {HygieneCode.EVG001, HygieneCode.EVG002, HygieneCode.EVG004}.issubset(codes)

    # Invalid evg003_scopes entry fails cleanly via ValueError.
    (tmp_path / "pyproject.toml").write_text(
        "[tool.agentic-hygiene]\n"
        'profile = "repo"\n'
        'scan_scope = ["root", "rules"]\n'
        'evg003_scopes = ["bogus_scope"]\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Invalid evg003_scopes entry"):
        run_hygiene_check(tmp_path, strict=True)
