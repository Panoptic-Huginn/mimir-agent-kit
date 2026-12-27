"""Comprehensive unit and subprocess tests for scripts/hooks/git_github_guard.py."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts.hooks.git_github_guard import (
    evaluate_pre_tool_use,
    main,
    process_stdin_text,
)


REPO_ROOT = Path(__file__).resolve().parent.parent
GUARD_SCRIPT = REPO_ROOT / "scripts" / "hooks" / "git_github_guard.py"
RUN_HOOK_SH = REPO_ROOT / "scripts" / "hooks" / "run_hook.sh"


def _init_git_repo(
    repo_dir: Path, branch: str = "main", *, commit: bool = True
) -> None:
    """Create a minimal temporary Git repository on ``branch``."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "init", "-b", branch],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=5.0,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=5.0,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=5.0,
    )
    if commit:
        (repo_dir / "README.md").write_text("# Demo\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", "README.md"],
            cwd=repo_dir,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5.0,
        )
        subprocess.run(
            ["git", "commit", "-m", "chore: initial commit"],
            cwd=repo_dir,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=5.0,
        )


def _run_command_payload(command: str, cwd: Path) -> dict[str, object]:
    """Build a camelCase PreToolUse payload for ``run_command``.

    Args:
        command: Shell command line string.
        cwd: Working directory path.

    Returns:
        PreToolUse protojson payload dictionary.
    """
    return {
        "conversationId": "conv-test-001",
        "workspacePaths": [str(cwd)],
        "cwd": str(cwd),
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "toolu_01",
            "name": "run_command",
            "args": {"CommandLine": command},
        },
    }


def _mcp_payload(tool_name: str, args: dict[str, object]) -> dict[str, object]:
    """Build a camelCase PreToolUse payload for an MCP tool call.

    Args:
        tool_name: Tool call name (``call_mcp_tool`` or ``mcp_*``).
        args: Tool argument mapping.

    Returns:
        PreToolUse protojson payload dictionary.
    """
    return {
        "conversationId": "conv-test-002",
        "workspacePaths": [str(REPO_ROOT)],
        "cwd": str(REPO_ROOT),
        "hookEventName": "PreToolUse",
        "toolCall": {
            "id": "toolu_02",
            "name": tool_name,
            "args": args,
        },
    }


# ---------------------------------------------------------------------------
# Clause (a): git commit --no-verify / -n (including combined short flags)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        'git commit --no-verify -m "feat: add guard"',
        'git commit -m "feat: add guard" --no-verify',
        'git commit -n -m "feat: add guard"',
        'git commit -nm "feat: add guard"',
        'git commit -anm "feat: add guard"',
        'git commit -sanm "feat: add guard"',
        'git -C . commit -nm "feat: add guard"',
        'GIT_AUTHOR_NAME=Bot git commit --no-verify -m "x"',
        'env FOO=1 git commit -n -m "x"',
        'git status && git commit -nm "x"',
        'sh -c "git commit --no-verify -m x"',
        "bash -lc 'git commit -anm x'",
        'git commit --gpg-sign --no-verify -m "x"',
        'git commit --untracked-files --no-verify -m "x"',
        'git --exec-path commit --no-verify -m "x"',
    ],
)
def test_deny_git_commit_no_verify_variants(tmp_path: Path, command: str) -> None:
    """Hard deny git commit with --no-verify, -n, or combined short flags."""
    repo = tmp_path / "repo"
    _init_git_repo(repo, branch="feat/73-test")
    res = evaluate_pre_tool_use(_run_command_payload(command, repo))
    assert res["decision"] == "deny"
    assert "--no-verify" in res["reason"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        'git commit -m "never pass --no-verify or -n"',
        "git commit -am 'docs: explain --no-verify and -nm flags'",
        'git commit -m "--no-verify"',
        'git commit -m "-n"',
        "git commit -m-n",
        "git commit -am-n",
        "git commit --file -n",
        "git commit -- --no-verify",
        'echo "git commit --no-verify -nm foo"',
        "rg --no-verify scripts/",
        "# git commit --no-verify\ngit status",
        "git commit --help",
    ],
)
def test_allow_non_bypass_commit_messages_and_non_git_commands(
    tmp_path: Path, command: str
) -> None:
    """Avoid false positives inside quoted commit messages, option values, comments, or non-git commands."""
    repo = tmp_path / "repo"
    _init_git_repo(repo, branch="feat/73-test")
    res = evaluate_pre_tool_use(_run_command_payload(command, repo))
    assert res == {"decision": "allow"}


# ---------------------------------------------------------------------------
# Clause (b): direct git commit on main/master + halos-practice-labs exemption
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize("branch", ["main", "master"])
def test_deny_direct_git_commit_on_protected_branches(
    tmp_path: Path, branch: str
) -> None:
    """Hard deny direct git commit when active branch is main or master."""
    repo = tmp_path / f"repo-{branch}"
    _init_git_repo(repo, branch=branch)
    res = evaluate_pre_tool_use(
        _run_command_payload('git commit -m "chore: direct commit"', repo)
    )
    assert res["decision"] == "deny"
    assert branch in res["reason"]


@pytest.mark.unit
def test_deny_direct_git_commit_on_unborn_main_branch(tmp_path: Path) -> None:
    """Hard deny direct git commit even on a freshly initialized unborn main branch."""
    repo = tmp_path / "unborn"
    _init_git_repo(repo, branch="main", commit=False)
    res = evaluate_pre_tool_use(
        _run_command_payload('git commit -m "chore: first commit"', repo)
    )
    assert res["decision"] == "deny"
    assert "main" in res["reason"]


@pytest.mark.unit
def test_deny_direct_git_commit_via_cd_or_dash_c_or_checkout_chain(
    tmp_path: Path,
) -> None:
    """Catch commits targeting main via cd, git -C, or chained git checkout main."""
    main_repo = tmp_path / "main_repo"
    feat_repo = tmp_path / "feat_repo"
    _init_git_repo(main_repo, branch="main")
    _init_git_repo(feat_repo, branch="feat/73-work")

    res_cd = evaluate_pre_tool_use(
        _run_command_payload(f'cd "{main_repo}" && git commit -m "oops"', feat_repo)
    )
    assert res_cd["decision"] == "deny"

    res_dash_c = evaluate_pre_tool_use(
        _run_command_payload(f'git -C "{main_repo}" commit -m "oops"', feat_repo)
    )
    assert res_dash_c["decision"] == "deny"

    res_switch_main = evaluate_pre_tool_use(
        _run_command_payload('git checkout main && git commit -m "oops"', feat_repo)
    )
    assert res_switch_main["decision"] == "deny"


@pytest.mark.unit
def test_allow_chained_branch_creation_from_main_before_commit(tmp_path: Path) -> None:
    """Allow chained 'git checkout -b feat/... && git commit' starting from main."""
    repo = tmp_path / "repo"
    _init_git_repo(repo, branch="main")
    res = evaluate_pre_tool_use(
        _run_command_payload(
            'git checkout -b feat/73-clean && git commit -m "feat: work"', repo
        )
    )
    assert res == {"decision": "allow"}


@pytest.mark.unit
def test_allow_halos_practice_labs_exemptions_lab_branch_and_worktrees(
    tmp_path: Path,
) -> None:
    """Preserve halos-practice-labs exemption for lab/* branches and worktrees/* CWD or git-dir."""
    # 1. lab/* branch
    lab_repo = tmp_path / "halos-practice-labs"
    _init_git_repo(lab_repo, branch="lab/nv01/scenario-1")
    res_lab = evaluate_pre_tool_use(
        _run_command_payload('git commit -m "wip: practice attempt"', lab_repo)
    )
    assert res_lab == {"decision": "allow"}

    # 2. CWD under worktrees/* even if branch is main
    wt_cwd = tmp_path / "halos-practice-labs-wt" / "worktrees" / "scn_001"
    _init_git_repo(wt_cwd, branch="main")
    res_wt_cwd = evaluate_pre_tool_use(
        _run_command_payload('git commit -m "wip: sandbox commit"', wt_cwd)
    )
    assert res_wt_cwd == {"decision": "allow"}

    # 3. Git worktree whose git-dir lies under .git/worktrees/*
    base_repo = tmp_path / "base_repo"
    _init_git_repo(base_repo, branch="feat/base")
    wt_checkout = tmp_path / "external_wt"
    subprocess.run(
        ["git", "worktree", "add", "-b", "main", str(wt_checkout)],
        cwd=base_repo,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=5.0,
    )
    res_wt_gitdir = evaluate_pre_tool_use(
        _run_command_payload('git commit -m "wip: worktree commit"', wt_checkout)
    )
    assert res_wt_gitdir == {"decision": "allow"}

    # 4. --no-verify is STILL denied inside worktrees/*
    res_wt_noverify = evaluate_pre_tool_use(
        _run_command_payload('git commit --no-verify -m "bad"', wt_cwd)
    )
    assert res_wt_noverify["decision"] == "deny"


# ---------------------------------------------------------------------------
# Clause (c): unleased git push --force / -f vs --force-with-lease
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        "git push --force",
        "git push --force origin feat/73",
        "git push -f",
        "git push -f origin feat/73",
        "git push -uf origin HEAD",
        "git push -fu origin HEAD",
        "git push origin feat#1 --force",
        "git status && git push -f origin HEAD",
        "git push --signed --force origin feat/73",
        "git push --force-with-lease --force origin feat/73",
        "git push --force --force-with-lease origin feat/73",
        "git push -f --force-with-lease origin feat/73",
        "git push --no-force --force origin feat/73",
    ],
)
def test_deny_unleased_git_push_force(tmp_path: Path, command: str) -> None:
    """Hard deny unleased git push --force / -f."""
    res = evaluate_pre_tool_use(_run_command_payload(command, tmp_path))
    assert res["decision"] == "deny"
    assert "--force-with-lease" in res["reason"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        "git push --force-with-lease origin HEAD",
        "git push --force-with-lease=refs/heads/feat/73 origin feat/73",
        "git push --force-if-includes --force-with-lease origin HEAD",
        "git push --no-force origin HEAD",
        "git push --force --no-force origin HEAD",
        "git push -u origin HEAD",
        "git push -o -f origin HEAD",
        "git push -- --force",
        'echo "git push --force"',
    ],
)
def test_allow_leased_or_normal_git_push(tmp_path: Path, command: str) -> None:
    """Allow normal pushes and leased force pushes (--force-with-lease)."""
    res = evaluate_pre_tool_use(_run_command_payload(command, tmp_path))
    assert res == {"decision": "allow"}


# ---------------------------------------------------------------------------
# Clause (d): hardened force_ask on MCP merge/delete and gh pr merge / repo delete
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    ("tool_name", "args"),
    [
        (
            "call_mcp_tool",
            {
                "ServerName": "mimir-agent-kit_github",
                "ToolName": "merge_pull_request",
                "Arguments": {"pullNumber": 74},
            },
        ),
        (
            "call_mcp_tool",
            {
                "ServerName": "mimir-agent-kit_github",
                "ToolName": "delete_repository",
                "Arguments": {"owner": "Panoptic-Huginn", "repo": "demo"},
            },
        ),
        ("mcp_github_merge_pull_request", {"pullNumber": 74}),
        ("mcp_mimir-agent-kit_github_merge_pull_request", {"pullNumber": 74}),
        ("mcp_github_delete_repository", {"repo": "demo"}),
        ("mcp_mimir-agent-kit_github_delete_repository", {"repo": "demo"}),
    ],
)
def test_force_ask_on_mcp_merge_and_delete(
    tool_name: str, args: dict[str, object]
) -> None:
    """Emit hardened force_ask for merge_pull_request and delete_repository via MCP."""
    res = evaluate_pre_tool_use(_mcp_payload(tool_name, args))
    assert res["decision"] == "force_ask"
    assert "Human confirmation required" in res["reason"]


@pytest.mark.unit
@pytest.mark.parametrize(
    ("tool_name", "args"),
    [
        (
            "call_mcp_tool",
            {
                "ServerName": "mimir-agent-kit_github",
                "ToolName": "create_pull_request",
                "Arguments": {"title": "feat: safe"},
            },
        ),
        ("mcp_mimir-agent-kit_github_pull_request_read", {"pullNumber": 74}),
        ("read_file", {"Path": "README.md"}),
    ],
)
def test_allow_non_destructive_mcp_and_other_tools(
    tool_name: str, args: dict[str, object]
) -> None:
    """Allow ordinary MCP and non-gated tool invocations."""
    res = evaluate_pre_tool_use(_mcp_payload(tool_name, args))
    assert res == {"decision": "allow"}


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 74 --squash",
        "gh pr merge -R Panoptic-Huginn/mimir-agent-kit 74",
        "gh repo delete Panoptic-Huginn/demo --yes",
        "git status && gh pr merge 74 --squash",
        "echo ready; gh repo delete Panoptic-Huginn/demo",
        "git status\ngh pr merge 74",
        "sh -c 'gh pr merge 74 --squash'",
        "pixi run gh pr merge 74 --squash",
    ],
)
def test_force_ask_on_gh_merge_and_delete_including_chains(
    tmp_path: Path, command: str
) -> None:
    """Emit hardened force_ask for gh pr merge and gh repo delete, even when chained."""
    res = evaluate_pre_tool_use(_run_command_payload(command, tmp_path))
    assert res["decision"] == "force_ask"
    assert "Human confirmation required" in res["reason"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "command",
    [
        "gh pr view 74",
        "gh pr checks 74",
        "gh repo list Panoptic-Huginn",
        "gh pr merge --help",
        "gh repo delete --help",
        'echo "gh pr merge 74"',
        "printf 'gh repo delete foo/bar'",
    ],
)
def test_allow_safe_gh_commands_and_quoted_mentions(
    tmp_path: Path, command: str
) -> None:
    """Allow read-only gh commands, help queries, and quoted string mentions."""
    res = evaluate_pre_tool_use(_run_command_payload(command, tmp_path))
    assert res == {"decision": "allow"}


@pytest.mark.unit
def test_deny_takes_precedence_over_force_ask_in_chained_command(
    tmp_path: Path,
) -> None:
    """When a chained command triggers both deny and force_ask, hard deny wins."""
    repo = tmp_path / "repo"
    _init_git_repo(repo, branch="feat/73")
    res = evaluate_pre_tool_use(
        _run_command_payload(
            'gh pr merge 74 --squash && git commit --no-verify -m "bad"', repo
        )
    )
    assert res["decision"] == "deny"


# ---------------------------------------------------------------------------
# Fail-safe exit-0 error trapping & End-to-End Subprocess Execution
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_stdin",
    [
        "",
        "   \n  ",
        "{not valid json",
        "null",
        '["list", "not", "object"]',
        '{"toolCall": "not-a-dict"}',
        '{"toolCall": {"name": 123, "args": []}}',
    ],
)
def test_fail_safe_on_malformed_stdin_payloads(bad_stdin: str) -> None:
    """Malformed or empty stdin never raises and safely emits allow."""
    assert process_stdin_text(bad_stdin) == {"decision": "allow"}


@pytest.mark.unit
def test_fail_safe_on_git_subprocess_timeout(tmp_path: Path) -> None:
    """Subprocess timeout while querying git branch fails safely with allow."""
    with patch(
        "scripts.hooks.git_github_guard.subprocess.run",
        side_effect=subprocess.TimeoutExpired(cmd=["git"], timeout=2.0),
    ):
        res = evaluate_pre_tool_use(
            _run_command_payload('git commit -m "feat: safe"', tmp_path)
        )
    assert res == {"decision": "allow"}


@pytest.mark.unit
def test_main_exits_zero_even_when_stdin_read_raises(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """main() traps unexpected I/O exceptions, emits allow JSON, and exits 0."""
    with patch.object(sys.stdin, "read", side_effect=RuntimeError("boom")):
        exit_code = main()
    captured = capsys.readouterr()
    assert exit_code == 0
    assert json.loads(captured.out) == {"decision": "allow"}


@pytest.mark.integration
def test_hook_launcher_end_to_end_subprocess_contract(tmp_path: Path) -> None:
    """Verify hooks.json command runs via run_hook.sh with exit 0 and valid camelCase JSON."""
    assert RUN_HOOK_SH.is_file()
    assert os.access(RUN_HOOK_SH, os.X_OK)
    assert GUARD_SCRIPT.is_file()
    assert os.access(GUARD_SCRIPT, os.X_OK)

    # 1. Deny case via run_hook.sh
    deny_payload = json.dumps(_run_command_payload('git commit -nm "bypass"', tmp_path))
    proc_deny = subprocess.run(
        [str(RUN_HOOK_SH), "./scripts/hooks/git_github_guard.py"],
        cwd=REPO_ROOT,
        input=deny_payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10.0,
        check=False,
    )
    assert proc_deny.returncode == 0, proc_deny.stderr
    deny_out = json.loads(proc_deny.stdout)
    assert deny_out["decision"] == "deny"
    assert isinstance(deny_out["reason"], str)

    # 2. Force-ask case via run_hook.sh
    ask_payload = json.dumps(
        _mcp_payload(
            "call_mcp_tool",
            {"ServerName": "mimir-agent-kit_github", "ToolName": "merge_pull_request"},
        )
    )
    proc_ask = subprocess.run(
        [str(RUN_HOOK_SH), "./scripts/hooks/git_github_guard.py"],
        cwd=REPO_ROOT,
        input=ask_payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10.0,
        check=False,
    )
    assert proc_ask.returncode == 0, proc_ask.stderr
    ask_out = json.loads(proc_ask.stdout)
    assert ask_out["decision"] == "force_ask"

    # 3. Malformed stdin still exits 0 with {"decision": "allow"}
    proc_bad = subprocess.run(
        [str(RUN_HOOK_SH), "./scripts/hooks/git_github_guard.py"],
        cwd=REPO_ROOT,
        input="{corrupt-json",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10.0,
        check=False,
    )
    assert proc_bad.returncode == 0, proc_bad.stderr
    assert json.loads(proc_bad.stdout) == {"decision": "allow"}


@pytest.mark.integration
def test_run_hook_sh_fail_safe_when_pixi_unavailable_and_python_below_314(
    tmp_path: Path,
) -> None:
    """run_hook.sh exits 0 with allow JSON when .pixi is missing, pixi fails, and python3 < 3.14."""
    fake_plugin = tmp_path / "plugin"
    (fake_plugin / "scripts" / "hooks").mkdir(parents=True)
    (fake_plugin / "pixi.toml").write_text(
        '[workspace]\nname = "fake"\n', encoding="utf-8"
    )
    launcher = fake_plugin / "scripts" / "hooks" / "run_hook.sh"
    launcher.write_text(RUN_HOOK_SH.read_text(encoding="utf-8"), encoding="utf-8")
    launcher.chmod(0o755)
    guard = fake_plugin / "scripts" / "hooks" / "git_github_guard.py"
    guard.write_text(GUARD_SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
    guard.chmod(0o755)

    # Create a controlled PATH with failing pixi and < 3.14 python3 stubs.
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_pixi = fake_bin / "pixi"
    fake_pixi.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    fake_pixi.chmod(0o755)
    fake_py3 = fake_bin / "python3"
    fake_py3.write_text(
        "#!/bin/sh\n"
        'if [ "${1:-}" = "-c" ]; then exit 1; fi\n'
        "echo 'SyntaxError: should never be invoked for <3.14' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    fake_py3.chmod(0o755)

    minimal_env = {
        "PATH": f"{fake_bin}:/usr/bin:/bin",
        "PLUGIN_ROOT": str(fake_plugin),
    }
    proc = subprocess.run(
        [str(launcher), "./scripts/hooks/git_github_guard.py"],
        cwd=fake_plugin,
        env=minimal_env,
        input=json.dumps(_run_command_payload('git commit -nm "x"', tmp_path)),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=5.0,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {"decision": "allow"}
    assert "SyntaxError" not in proc.stderr
