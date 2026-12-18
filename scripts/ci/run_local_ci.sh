#!/usr/bin/env bash
# ==============================================================================
# scripts/ci/run_local_ci.sh - Local CI Invariant Verification Gate
# Project: mimir-agent-kit
#
# Enforces Invariant 3 of rules/AGENTS.md:
# "Mandatory Pre-Commit Local CI Gate: NEVER run git commit until the
#  repository's full local CI suite has executed on the current working tree
#  and exited with status code 0."
#
# Sequential verification stages:
#   1. Single-lockfile policy & Pixi environment sync (reject uv.lock; pixi install --locked)
#   2. Curated git hooks on all files (pixi run prek run --all-files --show-diff-on-failure)
#   3. TOML formatting check (pixi run taplo fmt --check pyproject.toml pixi.toml)
#   4. Unused/missing/transitive dependency hygiene audit (pixi run deptry .)
#   5. Vulnerability & CVE dependency audit (pixi run pip-audit)
#   6. GitHub Actions workflow & composite action security audit (pixi run workflow-audit)
#   7. Comprehensive test suite execution (pixi run pytest)
# ==============================================================================

set -euo pipefail

# Determine repository root directory dynamically
SOURCE="${BASH_SOURCE[0]:-$0}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${SOURCE}")" && pwd)"
if command -v git &> /dev/null && git -C "${SCRIPT_DIR}" rev-parse --is-inside-work-tree &> /dev/null; then
    REPO_ROOT="$(git -C "${SCRIPT_DIR}" rev-parse --show-toplevel)"
else
    REPO_ROOT="$(cd -- "${SCRIPT_DIR}/../.." && pwd)"
fi
cd "${REPO_ROOT}"

# Configure terminal formatting / ANSI colors (disabled if stdout is not a TTY or NO_COLOR is set)
if [[ -t 1 ]] && [[ -z "${NO_COLOR:-}" ]]; then
    BOLD="\033[1m"
    DIM="\033[2m"
    GREEN="\033[0;32m"
    BLUE="\033[0;34m"
    CYAN="\033[0;36m"
    RED="\033[0;31m"
    RESET="\033[0m"
else
    BOLD=""
    DIM=""
    GREEN=""
    BLUE=""
    CYAN=""
    RED=""
    RESET=""
fi

# Help message
if [[ "${1:-}" == "-h" ]] || [[ "${1:-}" == "--help" ]]; then
    printf "%b\n" "${BOLD}Usage:${RESET} $(basename "$0") [pytest-options...]"
    printf "%b\n" ""
    printf "%b\n" "Runs the local CI invariant verification gate for mimir-agent-kit."
    printf "%b\n" ""
    printf "%b\n" "${BOLD}Verification Stages:${RESET}"
    printf "%b\n" "  1. Reject legacy uv.lock & run pixi install --locked"
    printf "%b\n" "  2. pixi run prek run --all-files --show-diff-on-failure"
    printf "%b\n" "  3. pixi run taplo fmt --check pyproject.toml pixi.toml"
    printf "%b\n" "  4. pixi run deptry ."
    printf "%b\n" "  5. pixi run pip-audit"
    printf "%b\n" "  6. pixi run workflow-audit (actionlint + zizmor)"
    printf "%b\n" "  7. pixi run pytest [pytest-options...]"
    printf "%b\n" ""
    printf "%b\n" "${BOLD}Exit Code:${RESET} 0 on success, non-zero (1) on any failure."
    exit 0
fi

# Track current stage for actionable diagnostic error reporting
CURRENT_STAGE="Initialization"
START_TIMESTAMP="$(date +%s)"

handle_error() {
    local exit_code="$?"
    printf "\n%b\n" "${RED}${BOLD}============================================================${RESET}" >&2
    printf "%b\n" "${RED}${BOLD}[LOCAL CI GATE FAILED]${RESET}" >&2
    printf "%b\n" "${RED}Stage:${RESET}     ${CURRENT_STAGE}" >&2
    printf "%b\n" "${RED}Exit Code:${RESET} ${exit_code}" >&2
    printf "%b\n" "${RED}${BOLD}============================================================${RESET}" >&2
    exit 1
}

trap handle_error ERR INT TERM

# Banner
printf "%b\n" "${BLUE}${BOLD}============================================================${RESET}"
printf "%b\n" "${BLUE}${BOLD}Mimir-Agent-Kit: Local Pre-Commit CI Gate (Pixi)${RESET}"
printf "%b\n" "${DIM}Root: ${REPO_ROOT}${RESET}"
printf "%b\n" "${BLUE}${BOLD}============================================================${RESET}"

# Verify pixi is installed and accessible
if ! command -v pixi &> /dev/null; then
    printf "%b\n" "${RED}[ERROR] 'pixi' executable not found in PATH.${RESET}" >&2
    printf "%b\n" "Please install pixi (https://pixi.sh/) to run local CI checks." >&2
    exit 1
fi

# Stage 1: Single-lockfile policy & Pixi lockfile synchronization
CURRENT_STAGE="Stage 1: pixi install --locked (single-lockfile policy)"
printf "\n%b\n" "${CYAN}--> [1/7] Verifying single-lockfile policy and pixi.lock consistency...${RESET}"
if [[ -f "${REPO_ROOT}/uv.lock" ]]; then
    printf "%b\n" "${RED}[ERROR] Legacy uv.lock detected; single-lockfile pixi.lock policy is enforced.${RESET}" >&2
    exit 1
fi
pixi install --locked
printf "%b\n" "${GREEN}✓ pixi.lock is synchronized with pixi.toml and pyproject.toml${RESET}"

# Stage 2: Curated pre-commit hooks via prek
# Skip 'no-commit-to-branch' during non-commit full-tree CI audits so local CI
# passes on both feature branches and 'main' checkouts (actual 'git commit'
# invocations still enforce 'no-commit-to-branch' via .git/hooks/pre-commit).
CURRENT_STAGE="Stage 2: pixi run prek run --all-files"
printf "\n%b\n" "${CYAN}--> [2/7] Running curated pre-commit hooks via prek on all files...${RESET}"
PRE_COMMIT_SKIP="no-commit-to-branch"
if [[ -n "${SKIP:-}" ]]; then
    PRE_COMMIT_SKIP="${SKIP},${PRE_COMMIT_SKIP}"
fi
SKIP="${PRE_COMMIT_SKIP}" pixi run prek run --all-files --show-diff-on-failure
printf "%b\n" "${GREEN}✓ All prek hooks passed${RESET}"

# Stage 3: TOML formatting check via taplo
CURRENT_STAGE="Stage 3: pixi run taplo fmt --check pyproject.toml pixi.toml"
printf "\n%b\n" "${CYAN}--> [3/7] Checking TOML formatting via taplo...${RESET}"
pixi run taplo fmt --check pyproject.toml pixi.toml
printf "%b\n" "${GREEN}✓ pyproject.toml and pixi.toml are properly formatted${RESET}"

# Stage 4: Dependency hygiene check via deptry
CURRENT_STAGE="Stage 4: pixi run deptry ."
printf "\n%b\n" "${CYAN}--> [4/7] Auditing declared vs. imported dependencies via deptry...${RESET}"
pixi run deptry .
printf "%b\n" "${GREEN}✓ deptry reported zero dependency issues${RESET}"

# Stage 5: Dependency vulnerability audit via pip-audit
CURRENT_STAGE="Stage 5: pixi run pip-audit"
printf "\n%b\n" "${CYAN}--> [5/7] Scanning locked environment for CVEs via pip-audit...${RESET}"
pixi run pip-audit
printf "%b\n" "${GREEN}✓ pip-audit found zero known vulnerabilities${RESET}"

# Stage 6: GitHub Actions workflow & composite action security audit
CURRENT_STAGE="Stage 6: pixi run workflow-audit"
printf "\n%b\n" "${CYAN}--> [6/7] Auditing GitHub Actions workflows and composite actions (actionlint + zizmor)...${RESET}"
pixi run workflow-audit
printf "%b\n" "${GREEN}✓ actionlint and zizmor reported zero issues${RESET}"

# Stage 7: Comprehensive test suite
CURRENT_STAGE="Stage 7: pixi run pytest"
printf "\n%b\n" "${CYAN}--> [7/7] Running full test suite & agentic settings verification...${RESET}"
if [[ $# -gt 0 ]]; then
    pixi run pytest "$@"
else
    pixi run pytest
fi
printf "%b\n" "${GREEN}✓ All pytest test suites passed${RESET}"

# Success summary
END_TIMESTAMP="$(date +%s)"
DURATION=$((END_TIMESTAMP - START_TIMESTAMP))

printf "\n%b\n" "${GREEN}${BOLD}============================================================${RESET}"
printf "%b\n" "${GREEN}${BOLD}ALL LOCAL CI CHECKS PASSED SUCCESSFULLY in ${DURATION}s!${RESET}"
printf "%b\n" "${GREEN}${BOLD}============================================================${RESET}"
exit 0
