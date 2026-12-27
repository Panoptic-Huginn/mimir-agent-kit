"""Validator for Google Antigravity workspace and plugin rules (rules/ directory)."""

from typing import TYPE_CHECKING, Any

import yaml

from scripts.ci.check_agentic_hygiene import (
    EVG001_ANTIGRAVITY_VERSION_RE,
    EVG002_MODEL_ID_RE,
    EVG002_SHORT_TIER_RE,
    EVG003_TOOL_PIN_RE,
    EVG004_DEPRECATED_RE,
    GLOB_BRACE_RE,
    MAX_DESCRIPTION_CHARS,
    NEGATIVE_TRIGGER_RE,
    UTF8_BOM,
)
from scripts.validation.codes import ErrorCode
from scripts.validation.models import Severity


if TYPE_CHECKING:
    from pathlib import Path

    from scripts.validation.models import ValidationReport


MAX_RULE_FILE_BYTES = 24_000
MAX_ALWAYS_ON_TOKENS = 20_000
FRONTMATTER_SPLIT_PARTS = 3

VALID_TRIGGERS = frozenset({
    "always_on",
    "model_decision",
    "glob",
    "manual",
})

ALWAYS_ON_TRIGGERS = frozenset({
    "always_on",
})


def estimate_tokens(text: str) -> int:
    """Estimate token count for a text string using 4-chars-per-token heuristic.

    Args:
        text: Input text.

    Returns:
        Estimated token count.
    """
    return max(1, len(text) // 4) if text else 0


def _collect_flat_rule_files(
    directory: Path,
    report: ValidationReport,
) -> list[Path]:
    """Collect 1-level markdown files in ``directory`` and flag nested subdirectories.

    Args:
        directory: Rules directory (``rules/`` or ``.agents/rules/``).
        report: Aggregating ValidationReport.

    Returns:
        Sorted list of top-level markdown rule files inside ``directory``.
    """
    if not directory.is_dir():
        return []

    collected: list[Path] = []
    for entry in sorted(directory.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            report.add(
                code=ErrorCode.RUL007,
                message=(
                    f"Nested subdirectory '{entry.name}' inside '{directory.name}/' is ignored by Google Antigravity "
                    "(rules are scanned strictly 1 level deep)."
                ),
                severity=Severity.ERROR,
                path=entry,
                suggestion=f"Move markdown rules directly under '{directory.name}/'.",
            )
            continue
        if entry.is_file() and entry.suffix.lower() == ".md":
            collected.append(entry)
    return collected


def _check_evergreen_lines(
    content: str,
    rule_file: Path,
    report: ValidationReport,
) -> None:
    """Check a rule file for ``EVG001``-``EVG004`` evergreen hygiene violations.

    Args:
        content: Decoded UTF-8 rule text.
        rule_file: Path to the rule file.
        report: Aggregating ValidationReport.
    """
    for line_no, line in enumerate(content.splitlines(), start=1):
        if match := EVG001_ANTIGRAVITY_VERSION_RE.search(line):
            report.add(
                code=ErrorCode.EVG001,
                message=f"Hardcoded Antigravity / agy CLI version pin in '{rule_file.name}': {match.group(0)!r}.",
                severity=Severity.ERROR,
                path=rule_file,
                line=line_no,
                suggestion="Use evergreen phrasing ('Google Antigravity' / 'agy CLI') without version numbers.",
            )
        if match := EVG002_MODEL_ID_RE.search(line):
            report.add(
                code=ErrorCode.EVG002,
                message=f"Hardcoded LLM model ID or codename in '{rule_file.name}': {match.group(0)!r}.",
                severity=Severity.ERROR,
                path=rule_file,
                line=line_no,
                suggestion="Remove hardcoded model IDs/codenames or use abstract tiers.",
            )
        elif match := EVG002_SHORT_TIER_RE.search(line):
            report.add(
                code=ErrorCode.EVG002,
                message=f"Hardcoded model thinking-tier shorthand in '{rule_file.name}': {match.group(0)!r}.",
                severity=Severity.ERROR,
                path=rule_file,
                line=line_no,
                suggestion="Remove model thinking-tier shorthands; rely on native defaults.",
            )
        if match := EVG003_TOOL_PIN_RE.search(line):
            report.add(
                code=ErrorCode.EVG003,
                message=f"Volatile tool, skill-version, or GPU driver pin in '{rule_file.name}': {match.group(0)!r}.",
                severity=Severity.ERROR,
                path=rule_file,
                line=line_no,
                suggestion="Defer versions to manifests (pixi.toml, pyproject.toml, Cargo.toml, alire.toml).",
            )
        if match := EVG004_DEPRECATED_RE.search(line):
            report.add(
                code=ErrorCode.EVG004,
                message=f"Deprecated Antigravity syntax, directory, or retired tool in '{rule_file.name}': {match.group(0)!r}.",
                severity=Severity.ERROR,
                path=rule_file,
                line=line_no,
                suggestion="Use plain backticked relative paths, .agents/agents/, /swarm, and active tool names.",
            )


def _validate_trigger_schema(
    trigger_val: str,
    fm: dict[str, Any],
    rule_file: Path,
    report: ValidationReport,
) -> None:
    """Validate trigger-specific ``globs:`` and ``model_decision`` description contracts.

    Args:
        trigger_val: Validated strict ``snake_case`` trigger value.
        fm: Parsed YAML frontmatter mapping.
        rule_file: Path to the rule file.
        report: Aggregating ValidationReport.
    """
    if trigger_val == "glob":
        globs_val = fm.get("globs")
        if not isinstance(globs_val, str) or not globs_val.strip():
            report.add(
                code=ErrorCode.RUL006,
                message=f"Glob rule '{rule_file.name}' must define a non-empty quoted comma-string 'globs:' field.",
                severity=Severity.ERROR,
                path=rule_file,
                suggestion='Specify globs as a quoted string (e.g., globs: "*.py, **/*.py").',
            )
        elif GLOB_BRACE_RE.search(globs_val):
            report.add(
                code=ErrorCode.RUL006,
                message=(
                    f"Glob rule '{rule_file.name}' uses disallowed brace expansion in 'globs:': {globs_val!r}."
                ),
                severity=Severity.ERROR,
                path=rule_file,
                suggestion="Expand '{a,b}' brace expressions into comma-separated glob patterns.",
            )
    elif trigger_val == "model_decision":
        desc_val = fm.get("description")
        if not isinstance(desc_val, str) or not desc_val.strip():
            report.add(
                code=ErrorCode.RUL006,
                message=f"Model-decision rule '{rule_file.name}' missing required 'description' field.",
                severity=Severity.ERROR,
                path=rule_file,
                suggestion='Add a description (<= 1,024 chars) including an explicit "Don\'t use for..." boundary.',
            )
            return
        stripped_desc = desc_val.strip()
        if len(stripped_desc) > MAX_DESCRIPTION_CHARS:
            report.add(
                code=ErrorCode.RUL006,
                message=(
                    f"Rule '{rule_file.name}' description ({len(stripped_desc)} chars) exceeds "
                    f"{MAX_DESCRIPTION_CHARS} characters."
                ),
                severity=Severity.ERROR,
                path=rule_file,
                suggestion="Shorten description to <= 1,024 characters.",
            )
        if not NEGATIVE_TRIGGER_RE.search(stripped_desc):
            report.add(
                code=ErrorCode.RUL006,
                message=(
                    f"Model-decision rule '{rule_file.name}' description lacks an explicit negative trigger "
                    '(e.g., "Don\'t use for...").'
                ),
                severity=Severity.ERROR,
                path=rule_file,
                suggestion='Append a negative trigger boundary such as "Don\'t use for ..." to description.',
            )


def validate_rules(
    repo_root: Path,
    report: ValidationReport,
) -> None:
    """Validate repository and plugin rules against Google Antigravity specifications.

    Args:
        repo_root: Root path of repository or plugin.
        report: Aggregating ValidationReport.
    """
    # Check RUL001: Top-level AGENTS.md placed at plugin root
    root_agents_md = repo_root / "AGENTS.md"
    if root_agents_md.is_file():
        report.add(
            code=ErrorCode.RUL001,
            message=(
                "Top-level AGENTS.md placed at plugin root is ignored by Google Antigravity plugin runtime. Must be located at rules/AGENTS.md."
            ),
            severity=Severity.ERROR,
            path=root_agents_md,
            suggestion="Move AGENTS.md into rules/AGENTS.md.",
        )

    # Flat 1-level scan of rules/ and .agents/rules/
    rules_dir = repo_root / "rules"
    agents_rules_dir = repo_root / ".agents" / "rules"
    rules_files = _collect_flat_rule_files(rules_dir, report)
    rules_files.extend(_collect_flat_rule_files(agents_rules_dir, report))

    total_always_on_tokens = 0

    for rule_file in rules_files:
        try:
            raw_bytes = rule_file.read_bytes()
        except OSError as exc:
            report.add(
                code=ErrorCode.RUL004,
                message=f"Failed to read rule file {rule_file.name}: {exc}",
                severity=Severity.ERROR,
                path=rule_file,
            )
            continue

        if raw_bytes.startswith(UTF8_BOM):
            report.add(
                code=ErrorCode.RUL002,
                message=f"Rule file '{rule_file.name}' contains a disallowed UTF-8 BOM.",
                severity=Severity.ERROR,
                path=rule_file,
                line=1,
                suggestion="Save rule file as UTF-8 without BOM.",
            )
            raw_payload = raw_bytes[len(UTF8_BOM) :]
        else:
            raw_payload = raw_bytes

        try:
            content = raw_payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            report.add(
                code=ErrorCode.RUL004,
                message=f"Failed to read rule file {rule_file.name}: {exc}",
                severity=Severity.ERROR,
                path=rule_file,
            )
            continue

        file_bytes = len(raw_bytes)
        if file_bytes > MAX_RULE_FILE_BYTES:
            report.add(
                code=ErrorCode.RUL004,
                message=(
                    f"Rule file '{rule_file.name}' is {file_bytes} bytes, exceeding Google Antigravity {MAX_RULE_FILE_BYTES} byte hard cap."
                ),
                severity=Severity.ERROR,
                path=rule_file,
                suggestion="Refactor or modularize rules to stay within 24,000 bytes per file.",
            )

        _check_evergreen_lines(content, rule_file, report)

        # Check RUL002: Standalone rules/AGENTS.md must NOT have YAML frontmatter
        if (
            rule_file.name in {"AGENTS.md", "GEMINI.md"}
            and rule_file.parent == rules_dir
        ):
            if content.startswith("---\n"):
                report.add(
                    code=ErrorCode.RUL002,
                    message="Plugin rules/AGENTS.md must be plain Markdown without YAML frontmatter.",
                    severity=Severity.ERROR,
                    path=rule_file,
                    line=1,
                    suggestion="Remove YAML frontmatter from rules/AGENTS.md.",
                )
            total_always_on_tokens += estimate_tokens(content)
            continue

        # Check frontmatter and trigger for other rule files (e.g., .agents/rules/*.md)
        if content.startswith("---\n"):
            parts = content.split("---\n", 2)
            if len(parts) < FRONTMATTER_SPLIT_PARTS:
                report.add(
                    code=ErrorCode.RUL002,
                    message=f"Rule file '{rule_file.name}' missing closing YAML frontmatter delimiter (---).",
                    severity=Severity.ERROR,
                    path=rule_file,
                    line=1,
                    suggestion="Ensure YAML frontmatter is closed with a newline and delimiter (---).",
                )
                continue

            raw_yaml = parts[1]
            try:
                fm = yaml.safe_load(raw_yaml)
            except yaml.YAMLError as exc:
                report.add(
                    code=ErrorCode.RUL002,
                    message=f"Malformed YAML frontmatter in rule file '{rule_file.name}': {exc}",
                    severity=Severity.ERROR,
                    path=rule_file,
                    suggestion="Fix YAML syntax errors in rule frontmatter.",
                )
                continue

            if not isinstance(fm, dict):
                report.add(
                    code=ErrorCode.RUL002,
                    message=f"YAML frontmatter in rule file '{rule_file.name}' must evaluate to a dictionary/mapping.",
                    severity=Severity.ERROR,
                    path=rule_file,
                    suggestion="Structure frontmatter as key-value pairs (e.g. trigger: glob).",
                )
                continue

            if "trigger" not in fm:
                report.add(
                    code=ErrorCode.RUL003,
                    message=f"Missing 'trigger' enum in rule frontmatter in {rule_file.name}.",
                    severity=Severity.ERROR,
                    path=rule_file,
                    suggestion="Specify a valid snake_case trigger enum in frontmatter.",
                )
            else:
                trigger_val = str(fm["trigger"]).strip()
                if trigger_val not in VALID_TRIGGERS:
                    report.add(
                        code=ErrorCode.RUL003,
                        message=(
                            f"Invalid rule trigger '{trigger_val}' in {rule_file.name}. Must be one of: {', '.join(sorted(VALID_TRIGGERS))}"
                        ),
                        severity=Severity.ERROR,
                        path=rule_file,
                        suggestion="Use a strict snake_case trigger enum (always_on, model_decision, glob, manual).",
                    )
                else:
                    _validate_trigger_schema(trigger_val, fm, rule_file, report)
                    if trigger_val in ALWAYS_ON_TRIGGERS:
                        body_content = parts[2]
                        total_always_on_tokens += estimate_tokens(body_content)
        else:
            # Plain markdown rule without frontmatter defaults to always_on
            total_always_on_tokens += estimate_tokens(content)

    if total_always_on_tokens > MAX_ALWAYS_ON_TOKENS:
        report.add(
            code=ErrorCode.RUL004,
            message=(
                f"Aggregate always-on rules budget ({total_always_on_tokens} estimated tokens) exceeds Google Antigravity {MAX_ALWAYS_ON_TOKENS} token limit."
            ),
            severity=Severity.ERROR,
            path=rules_dir if rules_dir.is_dir() else repo_root,
            suggestion="Reduce always-on rules content or convert rules to model_decision/glob triggers.",
        )
