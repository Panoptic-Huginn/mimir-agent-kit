"""Repository-wide Antigravity plugin, skill, MCP config, and secret-hygiene tests."""

import json
import os
import re
from pathlib import Path
from typing import Any

import yaml

from scripts.ci.check_agentic_hygiene import EVG003_TOOL_PIN_RE, parse_frontmatter


REPO_ROOT = Path(__file__).resolve().parent.parent
MAX_PLUGIN_SKILL_BODY_BYTES = 24_000

EXPECTED_SKILLS = {
    "ada-pro",
    "ada-spark-pro",
    "avoiding-unsafe-rust",
    "c-pro",
    "cmake-pro",
    "cpp-pro",
    "github-flow-lifecycle",
    "github-ops",
    "go-pro",
    "jupyter-pro",
    "marimo-pair",
    "marimo-pro",
    "pdf-notebook-splitter",
    "python-pro",
    "rust-pro",
    "unsafe-rust-review",
}

EXPECTED_MCP_SERVERS = {
    "academic-mcp",
    "arxiv",
    "europe-pmc",
    "gemini-notebook",
    "github",
    "nasa_ads",
    "time",
    "workspace",
    "zotero",
}

TOOL_MANIFEST_PATH = REPO_ROOT / "scripts" / "validation" / "mcp_tool_manifest.json"
MAX_NAMESPACED_TOOL_IDENTIFIER = 64

BUILTIN_MCP_PLACEHOLDERS = {"PLUGIN_ROOT", "PLUGIN_DATA"}
VAR_PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z0-9_]+)\}")
MARKDOWN_REL_LINK_RE = re.compile(r"\]\((\.\.?/[^)#]+)(?:#[^)]*)?\)")

# Constructed via concatenation so this file never contains literal forbidden substrings.
FORBIDDEN_PATTERNS = [
    re.compile(r"/home/" + r"jamie-lapointe"),
    re.compile(r"/Users/" + r"jamie"),
    re.compile(r"Google" + r"Drive/agents"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgho_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bGOCSPX-[A-Za-z0-9_-]{15,}"),
    re.compile(r"\bAIzaSy[A-Za-z0-9_-]{25,}"),
]


def _split_frontmatter(markdown_text: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter and body from a `SKILL.md` file.

    Args:
        markdown_text: Full UTF-8 contents of `SKILL.md`.

    Returns:
        Tuple of `(frontmatter_dict, markdown_body)`.
    """
    assert markdown_text.startswith("---\n"), (
        "SKILL.md must begin with YAML frontmatter delimiter ---"
    )
    _, rest = markdown_text.split("---\n", 1)
    raw_yaml, body = rest.split("\n---\n", 1)
    parsed = yaml.safe_load(raw_yaml)
    assert isinstance(parsed, dict)
    return (parsed, body.lstrip("\n"))


def test_plugin_manifest_and_workspace_discovery_configs() -> None:
    """Validate `plugin.json`, `.agents/*.json`, `rules/AGENTS.md`, `LICENSE`, and `assets/logo.svg`."""
    manifest = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["name"] == "mimir-agent-kit"
    assert manifest["license"] == "Apache-2.0"
    assert (REPO_ROOT / manifest["logo"]).is_file()
    assert (REPO_ROOT / "LICENSE").is_file()
    assert not (REPO_ROOT / "AGENTS.md").exists(), (
        "Top-level AGENTS.md is ignored in plugins; keep in rules/AGENTS.md"
    )

    rules_md = (REPO_ROOT / "rules" / "AGENTS.md").read_text(encoding="utf-8")
    assert not rules_md.startswith("---"), (
        "Plugin rules/AGENTS.md must be plain Markdown without frontmatter"
    )
    assert "github-flow-lifecycle" in rules_md

    skills_cfg = json.loads(
        (REPO_ROOT / ".agents" / "skills.json").read_text(encoding="utf-8")
    )
    rules_cfg = json.loads(
        (REPO_ROOT / ".agents" / "rules.json").read_text(encoding="utf-8")
    )
    agents_cfg = json.loads(
        (REPO_ROOT / ".agents" / "agents.json").read_text(encoding="utf-8")
    )
    assert skills_cfg == {"entries": [{"path": "skills"}]}
    assert rules_cfg == {"entries": [{"path": "rules"}]}
    assert agents_cfg == {"entries": [{"path": "agents"}]}

    for glob_rule_name in ("rust-safety.md", "spark-safety.md"):
        rule_path = REPO_ROOT / "rules" / glob_rule_name
        assert rule_path.is_file(), f"Missing rules/{glob_rule_name}"
        rule_raw = rule_path.read_text(encoding="utf-8")
        assert len(rule_raw.encode("utf-8")) <= 3_000, (
            f"rules/{glob_rule_name} exceeds 3,000-byte budget"
        )
        rule_fm, rule_body = _split_frontmatter(rule_raw)
        assert rule_fm.get("trigger") == "glob"
        rule_globs = rule_fm.get("globs")
        assert isinstance(rule_globs, str)
        assert bool(rule_globs.strip())
        parsed_fm = parse_frontmatter(rule_raw)
        raw_globs = parsed_fm.raw_values.get("globs", "")
        assert len(raw_globs) >= 2, (
            f"rules/{glob_rule_name} globs must be a quoted YAML scalar, "
            f"got {raw_globs!r}"
        )
        assert raw_globs[0] in {'"', "'"}, (
            f"rules/{glob_rule_name} globs must start with a quote, got {raw_globs!r}"
        )
        assert raw_globs[-1] == raw_globs[0], (
            f"rules/{glob_rule_name} globs must end with a matching quote, "
            f"got {raw_globs!r}"
        )
        assert EVG003_TOOL_PIN_RE.search(rule_raw) is None, (
            f"rules/{glob_rule_name} contains a volatile EVG003 tool pin"
        )
        assert rule_body.startswith("# ")


def test_all_custom_skills_valid_and_within_plugin_byte_limit() -> None:
    """Ensure all 16 custom skills match directory names, stay under 24 KB body cap, and have valid links."""
    skills_dir = REPO_ROOT / "skills"
    discovered = {p.name for p in skills_dir.iterdir() if p.is_dir()}
    assert discovered == EXPECTED_SKILLS

    for skill_name in sorted(discovered):
        skill_file = skills_dir / skill_name / "SKILL.md"
        assert skill_file.is_file(), f"Missing SKILL.md in {skill_name}"
        frontmatter, body = _split_frontmatter(skill_file.read_text(encoding="utf-8"))
        assert frontmatter.get("name") == skill_name
        description = str(frontmatter.get("description", "")).strip()
        assert len(description) >= 20

        body_bytes = len(body.encode("utf-8"))
        assert body_bytes < MAX_PLUGIN_SKILL_BODY_BYTES, (
            f"{skill_name}/SKILL.md body is {body_bytes} bytes (>= {MAX_PLUGIN_SKILL_BODY_BYTES} plugin cap)"
        )

        for rel_target in MARKDOWN_REL_LINK_RE.findall(body):
            resolved = (skill_file.parent / rel_target).resolve()
            assert resolved.exists(), (
                f"Broken relative link {rel_target} in {skill_name}/SKILL.md"
            )


def test_custom_plugin_subagents_valid_and_abstract_model_tier() -> None:
    """Validate custom plugin subagents in `agents/*.md` use abstract model tiers and read-only tools."""
    agents_dir = REPO_ROOT / "agents"
    assert agents_dir.is_dir(), "Missing agents/ directory"

    allowed_abstract_models = {"inherit", "pro", "flash", "flash_lite"}
    mutating_tools = {"write_file", "edit_file", "delete_file"}
    discovered = sorted(agents_dir.glob("*.md"))
    assert {p.name for p in discovered} == {
        "ada-idiom-verifier.md",
        "spark-proof-verifier.md",
        "unsafe-rust-verifier.md",
    }

    for agent_file in discovered:
        frontmatter, body = _split_frontmatter(agent_file.read_text(encoding="utf-8"))
        assert frontmatter.get("name") == agent_file.stem
        description = str(frontmatter.get("description", "")).strip()
        assert len(description) >= 20
        assert frontmatter.get("model") in allowed_abstract_models, (
            f"{agent_file.name} must declare an abstract model tier in {sorted(allowed_abstract_models)}"
        )
        body_bytes = len(body.encode("utf-8"))
        assert body_bytes < MAX_PLUGIN_SKILL_BODY_BYTES, (
            f"agents/{agent_file.name} body is {body_bytes} bytes (>= {MAX_PLUGIN_SKILL_BODY_BYTES})"
        )
        assert body.startswith("# ")

    for verifier_name in (
        "ada-idiom-verifier",
        "spark-proof-verifier",
        "unsafe-rust-verifier",
    ):
        verifier_fm, _ = _split_frontmatter(
            (agents_dir / f"{verifier_name}.md").read_text(encoding="utf-8")
        )
        assert verifier_fm.get("name") == verifier_name
        assert verifier_fm.get("subagent") is True
        assert verifier_fm.get("mainAgent") is False
        assert verifier_fm.get("model") in allowed_abstract_models
        assert verifier_fm.get("commandExecutionPolicy") == "sandbox"
        assert verifier_fm.get("inheritMcp") is False
        assert verifier_fm.get("inheritCustomizations") is True
        verifier_tools = verifier_fm.get("tools")
        assert isinstance(verifier_tools, list)
        assert verifier_tools == [
            "read_file",
            "run_command",
            "search_web",
            "send_message",
        ]
        assert set(verifier_tools).isdisjoint(mutating_tools)


def test_bundled_executable_scripts() -> None:
    """Validate executable permissions on bundled Python scripts."""
    for script_path in (
        REPO_ROOT / "scripts" / "academic_mcp_server.py",
        REPO_ROOT / "scripts" / "github_mcp_launcher.py",
        REPO_ROOT / "scripts" / "nasa_ads_mcp_server.py",
        REPO_ROOT / "scripts" / "pdf_notebook_splitter.py",
        REPO_ROOT / "scripts" / "ci" / "snapshot_mcp_tools.py",
        REPO_ROOT / "skills" / "ada-pro" / "scripts" / "audit_ada_quality.py",
        REPO_ROOT / "skills" / "ada-spark-pro" / "scripts" / "audit_spark_proofs.py",
    ):
        assert script_path.is_file()
        assert os.access(script_path, os.X_OK), f"{script_path} must be executable (+x)"


def test_mcp_tool_manifest_covers_servers_and_fits_namespace_budget() -> None:
    """Every stdio server has a tool snapshot and every `mcp_<plugin>_<server>_<tool>` identifier is <= 64 chars."""
    plugin_name = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))[
        "name"
    ]
    servers: dict[str, Any] = json.loads(
        (REPO_ROOT / "mcp_config.json").read_text(encoding="utf-8")
    )["mcpServers"]
    manifest: dict[str, list[str]] = json.loads(
        TOOL_MANIFEST_PATH.read_text(encoding="utf-8")
    )

    stdio_servers = {name for name, spec in servers.items() if "command" in spec}
    assert set(manifest) == stdio_servers, (
        "Regenerate with scripts/ci/snapshot_mcp_tools.py"
    )
    for server_name, tools in manifest.items():
        assert tools, f"Manifest entry for {server_name} is empty"
        for tool_name in tools:
            identifier = f"mcp_{plugin_name}_{server_name}_{tool_name}"
            assert len(identifier) <= MAX_NAMESPACED_TOOL_IDENTIFIER, (
                f"{identifier} is {len(identifier)} chars (> 64); Antigravity will drop it"
            )

    forbidden_remote_file_tools = {
        "create_or_update_file",
        "delete_file",
        "push_files",
    }
    oversized_github_tools = {
        "list_org_repository_security_advisories",
        "manage_repository_notification_subscription",
    }
    github_spec = servers["github"]
    assert "--features=mcp_apps_disable_form_deferral" in github_spec["args"], (
        "github MCP server must pass --features=mcp_apps_disable_form_deferral"
    )
    assert (
        github_spec["env"].get("GITHUB_FEATURES") == "mcp_apps_disable_form_deferral"
    ), "github MCP server must set GITHUB_FEATURES=mcp_apps_disable_form_deferral"
    excluded_github_tools = {
        item.strip()
        for item in github_spec["env"]["GITHUB_EXCLUDE_TOOLS"].split(",")
        if item.strip()
    }
    assert forbidden_remote_file_tools <= excluded_github_tools
    assert oversized_github_tools <= excluded_github_tools
    assert forbidden_remote_file_tools.isdisjoint(manifest["github"])
    assert oversized_github_tools.isdisjoint(manifest["github"])
    assert "delete_repository" in manifest["github"]

    expected_gemini_notebook_tools = {
        "notebook_create",
        "notebook_list",
        "notebook_query",
        "server_info",
        "source_add",
        "studio_create",
    }
    assert expected_gemini_notebook_tools <= set(manifest["gemini-notebook"])


def test_mcp_config_variables_and_secret_hygiene() -> None:
    """Ensure every bundled MCP server declares matching `variables` metadata for every `${VAR}` placeholder."""
    mcp_cfg = json.loads((REPO_ROOT / "mcp_config.json").read_text(encoding="utf-8"))
    servers: dict[str, Any] = mcp_cfg["mcpServers"]
    assert set(servers) == EXPECTED_MCP_SERVERS

    for server_name, spec in servers.items():
        serialized = json.dumps({k: v for k, v in spec.items() if k != "variables"})
        referenced_vars = (
            set(VAR_PLACEHOLDER_RE.findall(serialized)) - BUILTIN_MCP_PLACEHOLDERS
        )
        declared_vars_list = spec.get("variables", [])
        declared_vars = {entry["name"] for entry in declared_vars_list}
        assert referenced_vars == declared_vars, (
            f"Server {server_name} placeholder mismatch: referenced={referenced_vars}, declared={declared_vars}"
        )
        for entry in declared_vars_list:
            assert entry.get("title"), (
                f"Missing variable title on {server_name}.{entry['name']}"
            )
            assert entry.get("description"), (
                f"Missing variable description on {server_name}.{entry['name']}"
            )


def test_zero_hardcoded_machine_paths_or_plaintext_secrets() -> None:
    """Scan all repository text files for leaked home paths, Google Drive mounts, or credential tokens."""
    excluded_dirs = {
        ".agents",
        ".agents/teamwork",
        ".basedpyright",
        ".direnv",
        ".gemini",
        ".git",
        ".idea",
        ".mypy_cache",
        ".pixi",
        ".pytest_cache",
        ".ruff_cache",
        ".rumdl_cache",
        ".ty_cache",
        ".venv",
        ".vscode",
        "__pycache__",
    }
    for path in REPO_ROOT.rglob("*"):
        if (
            any(part in excluded_dirs for part in path.parts)
            or any(
                str(path.relative_to(REPO_ROOT)).startswith(d) for d in excluded_dirs
            )
            or not path.is_file()
        ):
            continue
        if path.name.startswith(".coverage") or path.suffix in {
            ".png",
            ".jpg",
            ".jpeg",
            ".webp",
            ".ico",
            ".db",
        }:
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for pattern in FORBIDDEN_PATTERNS:
            match = pattern.search(content)
            assert match is None, (
                f"Forbidden pattern {pattern.pattern!r} found in {path.relative_to(REPO_ROOT)}"
            )


def test_pixi_manifest_lockfile_and_direnv_envrc() -> None:
    """Validate single-lockfile Pixi workspace (`pixi.toml`, `pixi.lock`, no `uv.lock`) and `.envrc`."""
    assert (REPO_ROOT / "pixi.toml").is_file(), "Missing pixi.toml"
    assert (REPO_ROOT / "pixi.lock").is_file(), "Missing pixi.lock"
    assert not (REPO_ROOT / "uv.lock").exists(), (
        "Legacy uv.lock must not coexist with pixi.lock"
    )
    assert (REPO_ROOT / ".gitattributes").is_file(), "Missing .gitattributes"
    gitattributes_text = (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "pixi.lock merge=binary" in gitattributes_text

    envrc_path = REPO_ROOT / ".envrc"
    assert envrc_path.is_file(), "Missing .envrc"
    envrc_text = envrc_path.read_text(encoding="utf-8")
    assert "direnv_version 2.38.2" in envrc_text
    assert "layout pixi -s bash --no-completions --change-ps1 false" in envrc_text
    assert "source_env_if_exists .envrc.local" in envrc_text
