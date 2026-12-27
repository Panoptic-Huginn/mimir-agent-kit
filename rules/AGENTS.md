# Global Agentic Git & GitHub Governance Rules

Uphold these universal invariants across `jamielapointe/*` personal and `Panoptic-Huginn/*` organization repositories:

## 1. Universal Identity, Tooling & Safety Invariants

1. **Dual-Owner Identity Routing:** Never pass `get_me.login` (`jamielapointe`) as repository `owner` for `Panoptic-Huginn/*` repositories. Always derive `owner` and `repo` from the target repository or `git remote get-url origin`; use `get_me.login` only for assignees, reviewers, or personal forks.
2. **Tooling Boundary:** Use **`github-mcp-server`** (registered as `mimir-agent-kit_github`) as primary for remote GitHub reads and writes, **`gh` CLI** (`--body-file -` single-quoted heredocs) only for REST/GraphQL gaps or Cloud Remote Agents, and **local workspace file tools and local `git` CLI** for all file edits, staging, commits, and pushes. Never invoke remote file-mutation MCP tools (`push_files`, `create_or_update_file`, `delete_file`).
3. **No MCP Form Hallucination & `--refresh-live` Self-Healing:** No interactive MCP App form is ever rendered in chat; never ask the user to click "Submit". If a GitHub MCP call returns `"An interactive form has been shown..."`, run `pixi run --frozen --manifest-path ~/.gemini/config/plugins/mimir-agent-kit/pixi.toml -x python ~/.gemini/config/plugins/mimir-agent-kit/scripts/github_mcp_launcher.py --refresh-live` and retry immediately (fall back to `gh` CLI when `ANTIGRAVITY_LS_ADDRESS` is unavailable).
4. **Multi-Agent MCP Boundary:** In `/swarm`, only the Coordinator holds `mimir-agent-kit_github` access; workers own local branches, edits, and local CI (using `workspace: "share"` or `"branch"` for concurrent edits) and post remote payloads to `@coordinator`. Subagents requiring MCP must use `TypeName: "self"` or `EnableMCPTools: true`.
5. **No Autonomous Merge & Destructive-Action Consent Gate:** **NEVER** merge a Pull Request (`merge_pull_request` or `gh pr merge`) **unless** the user explicitly requests it and all required CI checks and rulesets pass. Never delete, archive, transfer, or change repository visibility, delete releases/tags, or relax rulesets without explicit prior confirmation.

## 2. Mandatory Skill Routing

1. **Repository Edits, Commits, or Pull Requests -> `/github-flow-lifecycle`:** Activate `github-flow-lifecycle` for any file edit, commit, or PR: never commit to `main`, `master`, or detached `HEAD` (use `<type>/<issue-number>-<short-kebab-slug>` linked to a GitHub Issue), never pass `--no-verify` or `-n`, run full local CI to exit `0` before committing, and poll/self-heal remote CI after pushing.
2. **Non-Code GitHub Administration -> `/github-ops`:** Activate `/github-ops` for org/repo rulesets, issues, Projects v2, security alerts, releases, and discussions without repository file edits; hand off immediately to `/github-flow-lifecycle` if repository files change.
