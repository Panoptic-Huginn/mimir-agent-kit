#!/usr/bin/env python3
"""Fail-safe exit-0 Google Antigravity v2 PreToolUse Git & GitHub safety guard.

Reads camelCase protojson from stdin, evaluates deterministic Git and GitHub
safety boundaries, writes strict camelCase PreToolUse JSON to stdout, and
ALWAYS exits with status code 0 (trapping all JSON/runtime exceptions).

Policies enforced:
- Hard ``"deny"`` on ``run_command``:
  1. ``git commit`` with ``--no-verify`` or ``-n`` (including combined short
     flags such as ``-nm`` or ``-anm``, without false positives in quoted
     commit messages or non-git commands).
  2. Direct ``git commit`` on protected branches ``main`` or ``master``
     (preserving the ``halos-practice-labs`` exemption when the active branch
     matches ``lab/*`` or CWD/git-dir lies under ``worktrees/*``).
  3. Unleased ``git push`` with ``--force`` or ``-f`` without
     ``--force-with-lease``.
- Hardened ``"force_ask"`` one-time human prompt:
  1. MCP ``merge_pull_request`` / ``delete_repository`` via ``call_mcp_tool``
     or ``mcp_.*``.
  2. Shell ``gh pr merge`` / ``gh repo delete`` via ``run_command`` (including
     chained commands separated by ``&&``, ``||``, ``;``, ``|``, or newlines).
"""

import enum
import json
import re
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import] - invokes resolved git binary with fixed argv
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, cast


if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


SUBPROCESS_TIMEOUT_SECONDS = 2.0
MAX_SHELL_UNWRAP_DEPTH = 4
MIN_SHORT_C_FLAG_LEN = 2
MIN_SUBCOMMAND_PAIR = 2
MIN_CD_TOKENS = 2
PROTECTED_BRANCHES: frozenset[str] = frozenset({"main", "master"})

_ENV_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=(.*)$", re.DOTALL)

_GIT_GLOBAL_VALUE_FLAGS: frozenset[str] = frozenset({
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--super-prefix",
    "--config-env",
})
_GIT_COMMIT_SHORT_VALUE_CHARS: frozenset[str] = frozenset({"C", "c", "F", "m", "t"})
_GIT_COMMIT_LONG_VALUE_FLAGS: frozenset[str] = frozenset({
    "--reuse-message",
    "--reedit-message",
    "--fixup",
    "--squash",
    "--file",
    "--author",
    "--date",
    "--message",
    "--template",
    "--cleanup",
    "--pathspec-from-file",
    "--trailer",
})
_GIT_PUSH_SHORT_VALUE_CHARS: frozenset[str] = frozenset({"o"})
_GIT_PUSH_LONG_VALUE_FLAGS: frozenset[str] = frozenset({
    "--repo",
    "--receive-pack",
    "--exec",
    "--push-option",
    "--recurse-submodules",
})
_GH_VALUE_FLAGS: frozenset[str] = frozenset({
    "-R",
    "--repo",
    "-H",
    "--hostname",
    "-t",
    "--title",
    "-b",
    "--body",
    "-F",
    "--body-file",
    "--match-head-commit",
    "--author-email",
    "--subject",
    "-q",
    "--jq",
    "--template",
})
_SHELL_EXECUTABLES: frozenset[str] = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
_SIMPLE_WRAPPERS: frozenset[str] = frozenset({
    "command",
    "builtin",
    "noglob",
    "nohup",
    "time",
})
_ENV_VALUE_FLAGS: frozenset[str] = frozenset({"-u", "--unset", "-C", "--chdir"})
_SUDO_VALUE_FLAGS: frozenset[str] = frozenset({
    "-u",
    "-g",
    "-C",
    "-h",
    "-p",
    "-r",
    "-t",
})
_PIXI_RUN_VALUE_FLAGS: frozenset[str] = frozenset({
    "-e",
    "--environment",
    "-m",
    "--manifest-path",
    "--cwd",
})
_UV_RUN_VALUE_FLAGS: frozenset[str] = frozenset({
    "--project",
    "--directory",
    "--python",
    "--with",
    "--with-editable",
    "--with-requirements",
    "--group",
    "--extra",
    "-p",
})
_DOUBLE_QUOTE_ESCAPES: frozenset[str] = frozenset({'"', "\\", "$", "`"})
_CHAIN_SEPARATORS: frozenset[str] = frozenset({";", "|", "&", "\n", "(", ")"})
_DOUBLE_SEPARATORS: frozenset[str] = frozenset({"&", "|", ";"})
_BRANCH_CREATE_FLAGS: frozenset[str] = frozenset({
    "-b",
    "-B",
    "-c",
    "-C",
    "--create",
    "--force-create",
    "--orphan",
})


class DecisionKind(enum.StrEnum):
    """Canonical Google Antigravity v2 PreToolUse decisions emitted by this guard."""

    ALLOW = "allow"
    DENY = "deny"
    FORCE_ASK = "force_ask"


@dataclass(slots=True, frozen=True, kw_only=True)
class GuardResult:
    """Immutable PreToolUse evaluation result."""

    decision: DecisionKind
    reason: str | None = None

    def to_dict(self) -> dict[str, str]:
        """Serialize into strict camelCase protojson PreToolUse payload.

        Returns:
            Dictionary containing ``decision`` and optional ``reason``.
        """
        if self.reason is None:
            return {"decision": self.decision.value}
        return {"decision": self.decision.value, "reason": self.reason}


@dataclass(slots=True, frozen=True, kw_only=True)
class _GitInvocation:
    """Parsed git subcommand invocation with resolved global path flags."""

    subcommand: str
    sub_args: tuple[str, ...]
    effective_cwd: Path
    git_dir: Path | None


@dataclass(slots=True)
class _LexerState:
    """Mutable state for the POSIX shell command-chain lexer."""

    commands: list[list[str]] = field(default_factory=list)
    current_cmd: list[str] = field(default_factory=list)
    buf: list[str] = field(default_factory=list)
    has_token: bool = False
    quote_mode: str = ""

    def flush_token(self) -> None:
        """Append the buffered token to the active command if present."""
        if self.has_token:
            self.current_cmd.append("".join(self.buf))
            self.buf.clear()
            self.has_token = False

    def flush_cmd(self) -> None:
        """Finalize the active simple command and start a new segment."""
        self.flush_token()
        if self.current_cmd:
            self.commands.append(list(self.current_cmd))
            self.current_cmd.clear()


def _allow() -> GuardResult:
    """Construct an allow decision.

    Returns:
        Allow GuardResult.
    """
    return GuardResult(decision=DecisionKind.ALLOW)


def _deny(reason: str) -> GuardResult:
    """Construct a hard deny decision.

    Args:
        reason: Actionable explanation surfaced to the agent and user.

    Returns:
        Deny GuardResult.
    """
    return GuardResult(decision=DecisionKind.DENY, reason=reason)


def _force_ask(reason: str) -> GuardResult:
    """Construct a hardened one-time human confirmation decision.

    Args:
        reason: Human-facing confirmation prompt explanation.

    Returns:
        Force-ask GuardResult.
    """
    return GuardResult(decision=DecisionKind.FORCE_ASK, reason=reason)


def _as_str_object_dict(val: object) -> dict[str, object] | None:
    """Narrow an arbitrary JSON object to a string-keyed dictionary.

    Args:
        val: Arbitrary decoded JSON value.

    Returns:
        String-keyed dictionary copy or ``None`` if ``val`` is not a mapping.
    """
    if not isinstance(val, dict):
        return None
    raw_map = cast("dict[object, object]", val)
    if not all(isinstance(k, str) for k in raw_map):
        return None
    return {str(k): v for k, v in raw_map.items()}


def _as_str_list(val: object) -> list[str]:
    """Extract string entries from an optional JSON array.

    Args:
        val: Arbitrary decoded JSON value.

    Returns:
        List of non-empty strings.
    """
    if not isinstance(val, list):
        return []
    raw_list = cast("list[object]", val)
    return [item for item in raw_list if isinstance(item, str) and item.strip()]


def _normalize_exe_name(token: str) -> str:
    """Return normalized lowercase executable basename without ``.exe`` suffix.

    Args:
        token: Command token (may include directory components).

    Returns:
        Normalized command basename.
    """
    return Path(token).name.lower().removesuffix(".exe")


def _advance_quoted_char(command: str, idx: int, state: _LexerState) -> int:
    """Consume one character while inside single or double quotes.

    Args:
        command: Full shell command string.
        idx: Current index in ``command``.
        state: Mutable lexer state.

    Returns:
        Next index to inspect in ``command``.
    """
    ch = command[idx]
    if state.quote_mode == "'":
        if ch == "'":
            state.quote_mode = ""
        else:
            state.buf.append(ch)
        return idx + 1

    if ch == "\\" and idx + 1 < len(command):
        nxt = command[idx + 1]
        if nxt in _DOUBLE_QUOTE_ESCAPES:
            state.buf.append(nxt)
            return idx + 2
        if nxt == "\n":
            return idx + 2
    if ch == '"':
        state.quote_mode = ""
    else:
        state.buf.append(ch)
    return idx + 1


def _advance_unquoted_char(command: str, idx: int, state: _LexerState) -> int:
    """Consume one character while outside quotes.

    Args:
        command: Full shell command string.
        idx: Current index in ``command``.
        state: Mutable lexer state.

    Returns:
        Next index to inspect in ``command``.
    """
    ch = command[idx]
    length = len(command)

    if ch == "\\" and idx + 1 < length:
        nxt = command[idx + 1]
        if nxt != "\n":
            state.buf.append(nxt)
            state.has_token = True
        return idx + 2

    if ch in {"'", '"'}:
        state.quote_mode = ch
        state.has_token = True
        return idx + 1

    if ch == "#" and not state.has_token:
        newline_pos = command.find("\n", idx)
        return length if newline_pos == -1 else newline_pos

    if ch in {" ", "\t", "\r"}:
        state.flush_token()
        return idx + 1

    if ch in _CHAIN_SEPARATORS:
        state.flush_cmd()
        step = (
            2
            if ch in _DOUBLE_SEPARATORS and idx + 1 < length and command[idx + 1] == ch
            else 1
        )
        return idx + step

    state.buf.append(ch)
    state.has_token = True
    return idx + 1


def _split_shell_commands(command: str) -> list[list[str]]:
    """Tokenize a POSIX shell command string into chained simple commands.

    Preserves single/double quotes and backslash escapes so operators or flags
    inside quoted arguments (such as commit messages) never split commands or
    trigger false positives. Unquoted ``#`` starts a comment only at a word
    boundary. Never raises on malformed or unclosed quotes.

    Args:
        command: Raw shell command string.

    Returns:
        List of tokenized simple commands in execution order.
    """
    state = _LexerState()
    idx = 0
    length = len(command)
    while idx < length:
        if state.quote_mode:
            idx = _advance_quoted_char(command, idx, state)
        else:
            idx = _advance_unquoted_char(command, idx, state)
    state.flush_cmd()
    return state.commands


def _skip_wrapper_flags(
    tokens: Sequence[str],
    start_idx: int,
    value_flags: frozenset[str],
) -> int:
    """Advance past leading flags for a transparent command wrapper.

    Args:
        tokens: Full simple command token sequence.
        start_idx: First token index after the wrapper command name.
        value_flags: Wrapper flags that consume the following argument token.

    Returns:
        Index of the first wrapped command token.
    """
    idx = start_idx
    total = len(tokens)
    while idx < total and tokens[idx].startswith("-"):
        arg = tokens[idx]
        if arg == "--":
            return idx + 1
        idx += 2 if arg in value_flags else 1
    return idx


def _skip_env_wrapper(
    tokens: Sequence[str],
    start_idx: int,
    env_vars: dict[str, str],
) -> int:
    """Advance past ``env`` flags and inline ``KEY=VALUE`` assignments.

    Args:
        tokens: Full simple command token sequence.
        start_idx: Index immediately following ``env``.
        env_vars: Mutable dict recording extracted environment assignments.

    Returns:
        Index of the first command token after ``env`` arguments.
    """
    idx = start_idx
    total = len(tokens)
    while idx < total:
        arg = tokens[idx]
        if arg == "--":
            return idx + 1
        if arg in _ENV_VALUE_FLAGS:
            idx += 2
            continue
        if arg.startswith("-"):
            idx += 1
            continue
        if _ENV_ASSIGNMENT_RE.match(arg):
            key, val = arg.split("=", 1)
            env_vars[key] = val
            idx += 1
            continue
        break
    return idx


def _strip_env_and_wrappers(
    tokens: Sequence[str],
) -> tuple[list[str], dict[str, str]]:
    """Strip leading ``KEY=VAL`` assignments and transparent command wrappers.

    Args:
        tokens: Tokenized simple command.

    Returns:
        Tuple of ``(unwrapped_tokens, extracted_env_assignments)``.
    """
    env_vars: dict[str, str] = {}
    idx = 0
    total = len(tokens)

    while idx < total:
        tok = tokens[idx]
        if _ENV_ASSIGNMENT_RE.match(tok):
            key, val = tok.split("=", 1)
            env_vars[key] = val
            idx += 1
            continue

        exe = _normalize_exe_name(tok)
        if exe in _SIMPLE_WRAPPERS:
            idx = _skip_wrapper_flags(tokens, idx + 1, frozenset())
        elif exe == "env":
            idx = _skip_env_wrapper(tokens, idx + 1, env_vars)
        elif exe == "sudo":
            idx = _skip_wrapper_flags(tokens, idx + 1, _SUDO_VALUE_FLAGS)
        elif exe == "pixi" and idx + 1 < total and tokens[idx + 1] == "run":
            idx = _skip_wrapper_flags(tokens, idx + 2, _PIXI_RUN_VALUE_FLAGS)
        elif exe == "uv" and idx + 1 < total and tokens[idx + 1] == "run":
            idx = _skip_wrapper_flags(tokens, idx + 2, _UV_RUN_VALUE_FLAGS)
        else:
            break

    return (list(tokens[idx:]), env_vars)


def _extract_subshell_script(tokens: Sequence[str]) -> str | None:
    """Extract inline script argument from ``sh -c <script>`` / ``bash -lc <script>``.

    Args:
        tokens: Unwrapped command tokens.

    Returns:
        Inline script string if invocation executes a ``-c`` subshell, else ``None``.
    """
    if not tokens or _normalize_exe_name(tokens[0]) not in _SHELL_EXECUTABLES:
        return None
    idx = 1
    while idx < len(tokens):
        arg = tokens[idx]
        if arg == "--":
            return None
        if arg == "-c" or (
            arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]
        ):
            return tokens[idx + 1] if idx + 1 < len(tokens) else None
        if arg.startswith("-"):
            idx += 1
            continue
        return None
    return None


def _resolve_dir(raw_target: str, base_cwd: Path) -> Path:
    """Resolve a path argument relative to ``base_cwd``.

    Args:
        raw_target: Directory path string.
        base_cwd: Current working directory path.

    Returns:
        Resolved Path (without requiring existence).
    """
    candidate = Path(raw_target).expanduser()
    if not candidate.is_absolute():
        candidate = base_cwd / candidate
    return candidate.resolve(strict=False)


def _parse_git_invocation(
    tokens: Sequence[str],
    env_vars: Mapping[str, str],
    base_cwd: Path,
) -> _GitInvocation | None:
    """Parse global git flags and subcommand from unwrapped command tokens.

    Args:
        tokens: Unwrapped command tokens beginning with ``git``.
        env_vars: Environment variable overrides parsed ahead of the command.
        base_cwd: Effective working directory prior to ``-C`` flags.

    Returns:
        Parsed ``_GitInvocation`` or ``None`` if not a ``git`` subcommand call.
    """
    if not tokens or _normalize_exe_name(tokens[0]) != "git":
        return None

    effective_cwd = base_cwd
    raw_git_dir: str | None = env_vars.get("GIT_DIR")

    idx = 1
    total = len(tokens)
    while idx < total:
        arg = tokens[idx]
        if arg == "--":
            idx += 1
            break
        if arg == "-C" and idx + 1 < total:
            effective_cwd = _resolve_dir(tokens[idx + 1], effective_cwd)
            idx += 2
            continue
        if arg.startswith("-C") and len(arg) > MIN_SHORT_C_FLAG_LEN:
            effective_cwd = _resolve_dir(arg[2:], effective_cwd)
            idx += 1
            continue
        if arg == "--git-dir" and idx + 1 < total:
            raw_git_dir = tokens[idx + 1]
            idx += 2
            continue
        if arg.startswith("--git-dir="):
            raw_git_dir = arg.split("=", 1)[1]
            idx += 1
            continue
        if arg in _GIT_GLOBAL_VALUE_FLAGS:
            idx += 2
            continue
        if arg.startswith("-"):
            idx += 1
            continue
        break

    if idx >= total:
        return None

    resolved_git_dir = (
        _resolve_dir(raw_git_dir, effective_cwd)
        if raw_git_dir is not None and raw_git_dir.strip()
        else None
    )
    return _GitInvocation(
        subcommand=tokens[idx],
        sub_args=tuple(tokens[idx + 1 :]),
        effective_cwd=effective_cwd,
        git_dir=resolved_git_dir,
    )


def _commit_uses_no_verify(sub_args: Sequence[str]) -> bool:
    """Return True if ``git commit`` arguments include ``--no-verify`` or ``-n``.

    Correctly ignores flag-like strings inside ``-m``/``--message``/``-F``/``-t``
    option values, after ``--``, or attached after value-taking short options
    (such as ``-am-n``), while catching combined short flags like ``-nm`` or
    ``-anm``.

    Args:
        sub_args: Arguments following ``git commit``.

    Returns:
        True when hook verification is bypassed.
    """
    idx = 0
    total = len(sub_args)
    while idx < total:
        arg = sub_args[idx]
        if arg == "--":
            break
        if arg in {"-h", "--help"}:
            return False
        if arg == "--no-verify":
            return True
        if arg in _GIT_COMMIT_LONG_VALUE_FLAGS:
            idx += 2
            continue
        if arg.startswith("--"):
            idx += 1
            continue
        if arg.startswith("-") and len(arg) > 1:
            short_cluster = arg[1:]
            consumed_next = False
            for pos, ch in enumerate(short_cluster):
                if ch == "n":
                    return True
                if ch in _GIT_COMMIT_SHORT_VALUE_CHARS:
                    if pos == len(short_cluster) - 1:
                        consumed_next = True
                    break
            idx += 2 if consumed_next else 1
            continue
        idx += 1
    return False


def _commit_is_help_or_dry_run(sub_args: Sequence[str]) -> bool:
    """Return True when ``git commit`` is only requesting help or a dry run.

    Args:
        sub_args: Arguments following ``git commit``.

    Returns:
        True when the command will not create a commit.
    """
    idx = 0
    total = len(sub_args)
    while idx < total:
        arg = sub_args[idx]
        if arg == "--":
            break
        if arg in {"-h", "--help", "--dry-run"}:
            return True
        if arg in _GIT_COMMIT_LONG_VALUE_FLAGS:
            idx += 2
            continue
        if arg.startswith("-") and not arg.startswith("--") and len(arg) > 1:
            short_cluster = arg[1:]
            for pos, ch in enumerate(short_cluster):
                if ch in _GIT_COMMIT_SHORT_VALUE_CHARS:
                    if pos == len(short_cluster) - 1:
                        idx += 1
                    break
        idx += 1
    return False


def _push_is_unleased_force(sub_args: Sequence[str]) -> bool:
    """Return True if ``git push`` activates unleased ``--force`` or ``-f``.

    In ``git push``, passing ``--force`` or ``-f`` alongside
    ``--force-with-lease`` (in either order) overrides and disables the lease
    check. Only standalone ``--force-with-lease`` (or a later ``--no-force``)
    keeps the push leased/non-forced.

    Args:
        sub_args: Arguments following ``git push``.

    Returns:
        True when push performs an unleased force push.
    """
    has_force = False
    idx = 0
    total = len(sub_args)

    while idx < total:
        arg = sub_args[idx]
        if arg == "--":
            break
        if arg in {"-h", "--help"}:
            return False
        if arg == "--force":
            has_force = True
            idx += 1
            continue
        if arg == "--no-force":
            has_force = False
            idx += 1
            continue
        if arg in _GIT_PUSH_LONG_VALUE_FLAGS:
            idx += 2
            continue
        if arg.startswith("--"):
            idx += 1
            continue
        if arg.startswith("-") and len(arg) > 1:
            short_cluster = arg[1:]
            consumed_next = False
            for pos, ch in enumerate(short_cluster):
                if ch == "f":
                    has_force = True
                if ch in _GIT_PUSH_SHORT_VALUE_CHARS:
                    if pos == len(short_cluster) - 1:
                        consumed_next = True
                    break
            idx += 2 if consumed_next else 1
            continue
        idx += 1

    return has_force


def _detect_branch_switch(inv: _GitInvocation) -> str | None:
    """Extract target branch name from ``git checkout`` or ``git switch``.

    Used to track branch transitions within chained commands such as
    ``git checkout -b feat/1 && git commit`` or ``git checkout main && git commit``.

    Args:
        inv: Parsed git invocation.

    Returns:
        Target branch name when determinable, else ``None``.
    """
    if inv.subcommand not in {"checkout", "switch"}:
        return None
    args = inv.sub_args
    total = len(args)
    positional: list[str] = []
    switched: str | None = None

    for idx, arg in enumerate(args):
        if arg in {"--", "-h", "--help"}:
            return None
        if arg in _BRANCH_CREATE_FLAGS:
            switched = args[idx + 1] if idx + 1 < total else None
            break
        if arg.startswith(("--create=", "--force-create=")):
            switched = arg.split("=", 1)[1]
            break
        if not arg.startswith("-"):
            positional.append(arg)

    if switched is not None:
        return switched
    return positional[0] if len(positional) == 1 else None


def _is_under_worktrees(path: Path | None) -> bool:
    """Return True when ``path`` resides under a ``worktrees/`` directory.

    Args:
        path: Directory or git-dir path to inspect.

    Returns:
        True if ``worktrees`` appears as a path component.
    """
    return path is not None and "worktrees" in path.parts


def _run_git_query(
    git_args: Sequence[str],
    cwd: Path,
    git_dir: Path | None,
) -> str | None:
    """Execute a read-only ``git`` query with explicit UTF-8 encoding and timeout.

    Args:
        git_args: Arguments passed after ``git``.
        cwd: Working directory for git execution.
        git_dir: Optional explicit ``--git-dir`` override.

    Returns:
        Stripped stdout string on exit code 0, else ``None``.
    """
    git_exe = shutil.which("git")
    if git_exe is None:
        return None

    cmd: list[str] = [git_exe]
    if git_dir is not None:
        cmd.extend(["--git-dir", str(git_dir)])
    cmd.extend(git_args)
    run_cwd = cwd if cwd.is_dir() else None
    try:
        completed = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] - resolved git binary with static read-only args
            cmd,
            cwd=run_cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=SUBPROCESS_TIMEOUT_SECONDS,
            check=False,
        )
    except OSError, subprocess.SubprocessError:
        return None
    if completed.returncode != 0:
        return None
    output = completed.stdout.strip()
    return output or None


def _resolve_git_branch_and_dir(
    cwd: Path,
    explicit_git_dir: Path | None,
) -> tuple[str | None, Path | None]:
    """Query active git branch name and resolved git-dir for ``cwd``.

    Uses ``symbolic-ref --quiet --short HEAD`` first so unborn ``main``
    branches in freshly initialized repositories are detected cleanly, falling
    back to ``rev-parse --abbrev-ref HEAD``.

    Args:
        cwd: Effective working directory.
        explicit_git_dir: Optional explicit ``--git-dir`` from command/env.

    Returns:
        Tuple of ``(branch_name_or_none, resolved_git_dir_or_none)``.
    """
    resolved_git_dir = explicit_git_dir
    if resolved_git_dir is None:
        raw_git_dir = _run_git_query(("rev-parse", "--git-dir"), cwd, None)
        if raw_git_dir is not None:
            resolved_git_dir = _resolve_dir(raw_git_dir, cwd)

    branch = _run_git_query(
        ("symbolic-ref", "--quiet", "--short", "HEAD"),
        cwd,
        explicit_git_dir,
    )
    if branch is None:
        branch = _run_git_query(
            ("rev-parse", "--abbrev-ref", "HEAD"),
            cwd,
            explicit_git_dir,
        )
    return (branch, resolved_git_dir)


def _evaluate_gh_command(tokens: Sequence[str]) -> GuardResult | None:
    """Check whether unwrapped tokens invoke ``gh pr merge`` or ``gh repo delete``.

    Args:
        tokens: Unwrapped command tokens.

    Returns:
        ``force_ask`` GuardResult if matched, else ``None``.
    """
    if not tokens or _normalize_exe_name(tokens[0]) != "gh":
        return None

    positional: list[str] = []
    idx = 1
    total = len(tokens)
    while idx < total:
        arg = tokens[idx]
        if arg == "--":
            break
        if arg in {"-h", "--help", "--version"}:
            return None
        if arg in _GH_VALUE_FLAGS:
            idx += 2
            continue
        if arg.startswith("-"):
            idx += 1
            continue
        positional.append(arg)
        idx += 1

    if len(positional) >= MIN_SUBCOMMAND_PAIR:
        pair = (positional[0], positional[1])
        if pair == ("pr", "merge"):
            return _force_ask(
                "Human confirmation required: merging a Pull Request via "
                "'gh pr merge' requires explicit user approval."
            )
        if pair == ("repo", "delete"):
            return _force_ask(
                "Human confirmation required: deleting a GitHub repository via "
                "'gh repo delete' is destructive and requires explicit user approval."
            )
    return None


def _evaluate_mcp_tool(
    tool_name: str,
    args: Mapping[str, object],
) -> GuardResult:
    """Evaluate MCP tool calls (``call_mcp_tool`` or ``mcp_.*``) for gated operations.

    Args:
        tool_name: ``toolCall.name`` string.
        args: ``toolCall.args`` mapping.

    Returns:
        ``force_ask`` for ``merge_pull_request`` or ``delete_repository``, else ``allow``.
    """
    candidate_tool = ""
    if tool_name == "call_mcp_tool":
        for key in ("ToolName", "toolName", "tool_name", "name"):
            raw = args.get(key)
            if isinstance(raw, str) and raw.strip():
                candidate_tool = raw.strip()
                break
    elif tool_name.startswith("mcp_"):
        candidate_tool = tool_name

    if not candidate_tool:
        return _allow()

    if candidate_tool == "merge_pull_request" or candidate_tool.endswith(
        "_merge_pull_request"
    ):
        return _force_ask(
            "Human confirmation required: merging a Pull Request via MCP "
            f"('{candidate_tool}') requires explicit user approval."
        )
    if candidate_tool == "delete_repository" or candidate_tool.endswith(
        "_delete_repository"
    ):
        return _force_ask(
            "Human confirmation required: deleting a GitHub repository via MCP "
            f"('{candidate_tool}') is destructive and requires explicit user approval."
        )
    return _allow()


def _evaluate_git_commit(
    inv: _GitInvocation,
    tracked_branch: str | None,
) -> GuardResult | None:
    """Evaluate ``git commit`` against ``--no-verify`` and protected-branch rules.

    Args:
        inv: Parsed ``git commit`` invocation.
        tracked_branch: Branch selected earlier in the same shell chain, if any.

    Returns:
        ``deny`` GuardResult when a guardrail is violated, else ``None``.
    """
    if _commit_uses_no_verify(inv.sub_args):
        return _deny(
            "Blocked 'git commit' with '--no-verify' / '-n'. Run all pre-commit "
            "and local CI hooks before committing."
        )

    if (
        _commit_is_help_or_dry_run(inv.sub_args)
        or _is_under_worktrees(inv.effective_cwd)
        or _is_under_worktrees(inv.git_dir)
    ):
        return None

    branch = tracked_branch
    resolved_git_dir = inv.git_dir
    if branch is None:
        branch, resolved_git_dir = _resolve_git_branch_and_dir(
            inv.effective_cwd,
            inv.git_dir,
        )

    if (
        _is_under_worktrees(resolved_git_dir)
        or branch is None
        or branch.startswith("lab/")
    ):
        return None

    if branch in PROTECTED_BRANCHES:
        return _deny(
            f"Blocked direct 'git commit' on protected branch '{branch}'. "
            "Create an isolated feature branch (<type>/<issue>-<slug>) first."
        )
    return None


def _lookup_tracked_branch(
    cwd: Path,
    tracked_branch_by_cwd: Mapping[Path, str],
) -> str | None:
    """Resolve a branch switched earlier in the chain for ``cwd`` or an ancestor.

    Args:
        cwd: Effective working directory of the ``git commit`` command.
        tracked_branch_by_cwd: Mapping of switched directories to branch names.

    Returns:
        Tracked branch name if found for ``cwd`` or an ancestor directory.
    """
    for candidate in (cwd, *cwd.parents):
        if candidate in tracked_branch_by_cwd:
            return tracked_branch_by_cwd[candidate]
    return None


def _evaluate_git_invocation(
    git_inv: _GitInvocation,
    tracked_branch_by_cwd: dict[Path, str],
) -> GuardResult | None:
    """Evaluate one parsed ``git`` invocation and update tracked branch state.

    Args:
        git_inv: Parsed git invocation.
        tracked_branch_by_cwd: Mutable per-directory switched-branch map.

    Returns:
        ``deny`` GuardResult on policy violation, else ``None``.
    """
    if switched := _detect_branch_switch(git_inv):
        tracked_branch_by_cwd[git_inv.effective_cwd] = switched
        return None

    if git_inv.subcommand == "commit":
        return _evaluate_git_commit(
            git_inv,
            _lookup_tracked_branch(git_inv.effective_cwd, tracked_branch_by_cwd),
        )
    if git_inv.subcommand == "push" and _push_is_unleased_force(git_inv.sub_args):
        return _deny(
            "Blocked unleased force push ('git push --force' / '-f'). "
            "Use 'git push --force-with-lease' on a rebased feature branch instead."
        )
    return None


def _evaluate_shell_command_string(
    command: str,
    initial_cwd: Path,
    *,
    depth: int = 0,
) -> GuardResult:
    """Evaluate a shell command string (including chained & wrapped commands).

    Hard ``deny`` always takes precedence over ``force_ask``, which takes
    precedence over ``allow``.

    Args:
        command: Raw ``CommandLine`` string.
        initial_cwd: Initial working directory for the command.
        depth: Current recursion depth for nested ``sh -c`` unwrapping.

    Returns:
        Highest-precedence GuardResult across all commands in the chain.
    """
    if not command.strip() or depth > MAX_SHELL_UNWRAP_DEPTH:
        return _allow()

    current_cwd = initial_cwd
    tracked_branch_by_cwd: dict[Path, str] = {}
    pending_force_ask: GuardResult | None = None

    for raw_cmd in _split_shell_commands(command):
        tokens, env_vars = _strip_env_and_wrappers(raw_cmd)
        if not tokens:
            continue

        if _normalize_exe_name(tokens[0]) == "cd":
            if (
                len(tokens) >= MIN_CD_TOKENS
                and tokens[1] != "-"
                and not tokens[1].startswith("$")
            ):
                current_cwd = _resolve_dir(tokens[1], current_cwd)
            continue

        if subshell_script := _extract_subshell_script(tokens):
            nested = _evaluate_shell_command_string(
                subshell_script,
                current_cwd,
                depth=depth + 1,
            )
            if nested.decision is DecisionKind.DENY:
                return nested
            if nested.decision is DecisionKind.FORCE_ASK and pending_force_ask is None:
                pending_force_ask = nested
            continue

        if (gh_result := _evaluate_gh_command(tokens)) is not None:
            if pending_force_ask is None:
                pending_force_ask = gh_result
            continue

        if (
            git_inv := _parse_git_invocation(tokens, env_vars, current_cwd)
        ) is not None:
            git_result = _evaluate_git_invocation(git_inv, tracked_branch_by_cwd)
            if git_result is not None:
                return git_result

    return pending_force_ask if pending_force_ask is not None else _allow()


def _extract_command_line(args: Mapping[str, object]) -> str:
    """Extract shell command text from ``run_command`` arguments.

    Args:
        args: ``toolCall.args`` mapping.

    Returns:
        Command line string (empty string if missing).
    """
    for key in ("CommandLine", "commandLine", "command"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return ""


def _resolve_initial_cwd(
    payload: Mapping[str, object],
    args: Mapping[str, object],
) -> Path:
    """Resolve initial working directory from tool args, hook payload, or process CWD.

    Args:
        payload: Top-level hook stdin payload.
        args: ``toolCall.args`` mapping.

    Returns:
        Resolved working directory Path.
    """
    for mapping, keys in (
        (args, ("Cwd", "cwd", "workingDirectory")),
        (payload, ("cwd", "Cwd")),
    ):
        for key in keys:
            raw = mapping.get(key)
            if isinstance(raw, str) and raw.strip():
                return Path(raw).expanduser().resolve(strict=False)

    workspaces = _as_str_list(payload.get("workspacePaths"))
    if workspaces:
        return Path(workspaces[0]).expanduser().resolve(strict=False)

    return Path.cwd().resolve(strict=False)


def evaluate_pre_tool_use(payload: Mapping[str, object]) -> dict[str, str]:
    """Evaluate a deserialized ``PreToolUse`` camelCase protojson payload.

    Args:
        payload: Deserialized JSON object from stdin.

    Returns:
        Strict camelCase ``PreToolUse`` response dictionary.
    """
    tool_call = _as_str_object_dict(payload.get("toolCall"))
    if tool_call is None:
        return _allow().to_dict()

    raw_name = tool_call.get("name")
    tool_name = raw_name.strip() if isinstance(raw_name, str) else ""
    if not tool_name:
        return _allow().to_dict()

    args = _as_str_object_dict(tool_call.get("args")) or {}

    if tool_name == "run_command":
        command_line = _extract_command_line(args)
        if not command_line:
            return _allow().to_dict()
        initial_cwd = _resolve_initial_cwd(payload, args)
        return _evaluate_shell_command_string(command_line, initial_cwd).to_dict()

    if tool_name == "call_mcp_tool" or tool_name.startswith("mcp_"):
        return _evaluate_mcp_tool(tool_name, args).to_dict()

    return _allow().to_dict()


def process_stdin_text(raw_stdin: str) -> dict[str, str]:
    """Parse raw stdin JSON and evaluate ``PreToolUse`` safely without raising.

    Args:
        raw_stdin: Raw UTF-8 stdin payload string.

    Returns:
        Strict camelCase ``PreToolUse`` response dictionary (defaults to allow on errors).
    """
    try:
        stripped = raw_stdin.strip()
        if not stripped:
            return _allow().to_dict()
        parsed = cast("object", json.loads(stripped))
        payload = _as_str_object_dict(parsed)
        if payload is None:
            return _allow().to_dict()
        return evaluate_pre_tool_use(payload)
    except Exception:
        return _allow().to_dict()


def main() -> int:
    """Read PreToolUse protojson from stdin, emit decision JSON, and always exit 0.

    Returns:
        Always ``0`` (fail-safe exit-0 contract).
    """
    try:
        raw_input = sys.stdin.read()
        result = process_stdin_text(raw_input)
    except Exception:
        result = _allow().to_dict()
    try:
        sys.stdout.write(f"{json.dumps(result)}\n")
        sys.stdout.flush()
    except OSError:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
