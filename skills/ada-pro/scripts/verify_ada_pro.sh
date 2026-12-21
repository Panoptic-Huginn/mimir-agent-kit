#!/usr/bin/env bash
# ==============================================================================
# verify_ada_pro.sh - Isolated Alire Ada 2022 5-Step Pre-Commit Verification Gate
#
# Usage:
#   ./skills/ada-pro/scripts/verify_ada_pro.sh [target-crate-dir]
#
# Stages the target Alire crate (default: skills/ada-pro/examples) into an
# isolated temporary directory so the Git working tree stays 100% clean, and
# executes the mandatory 5-step Ada 2022 quality gate:
#   1. gnatformat --check across root and tests/*.gpr
#   2. Validation compilation (alr --non-interactive build --validation)
#   3. AUnit + GNAT.Debug_Pools test suite (alr --non-interactive test)
#   4. OS-aware ASan/UBSan (+ Linux TSan) sanitizer build & test execution
#   5. Static GPR, SAFETY, stack-usage (.su), and -gnatR2jms ABI audit (--strict)
# ==============================================================================

set -euo pipefail

SOURCE="${BASH_SOURCE[0]:-$0}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${SOURCE}")" && pwd)"
DEFAULT_CRATE_DIR="${SCRIPT_DIR}/../examples"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/../../.." && pwd)"
AUDIT_SCRIPT="${SCRIPT_DIR}/audit_ada_quality.py"

usage() {
    cat <<EOF
Usage: $(basename "$0") [target-crate-dir]

Stages target-crate-dir (default: ${DEFAULT_CRATE_DIR}) into an isolated
temporary workspace and executes the 5-step ISO Ada 2022 verification gate:
  1. gnatformat --check (root .gpr and tests/*.gpr when present)
  2. Validation build (alr --non-interactive build --validation)
  3. Hermetic test suite (alr --non-interactive test: AUnit + GNAT.Debug_Pools)
  4. OS-aware sanitizer build & execution (ASan/UBSan + Linux TSan)
  5. Quality, SAFETY, stack (.su), and C ABI audit (audit_ada_quality.py --strict)
EOF
}

if [[ "${1:-}" == "-h" ]] || [[ "${1:-}" == "--help" ]]; then
    usage
    exit 0
fi

export PATH="${HOME:-}/.local/bin:${PATH}"
if [[ -d "${HOME:-}/.pixi/bin" ]]; then
    export PATH="${HOME}/.pixi/bin:${PATH}"
fi

# Expose cached Alire gnatformat_bin release as fallback for external crates
# that do not declare gnatformat_bin directly in alire.toml.
if ! command -v gnatformat >/dev/null 2>&1 && [[ -d "${HOME:-}/.local/share/alire/releases" ]]; then
    GNATFORMAT_RELEASE_BIN="$(
        find "${HOME}/.local/share/alire/releases" -maxdepth 3 -type f -name gnatformat 2>/dev/null \
            | sort -r \
            | head -n 1 || true
    )"
    if [[ -n "${GNATFORMAT_RELEASE_BIN}" ]]; then
        export PATH="$(dirname -- "${GNATFORMAT_RELEASE_BIN}"):${PATH}"
    fi
fi

TARGET_INPUT="${1:-${DEFAULT_CRATE_DIR}}"
if [[ ! -d "${TARGET_INPUT}" ]]; then
    printf "[ERROR] Target crate directory does not exist: %s\n" "${TARGET_INPUT}" >&2
    exit 1
fi
TARGET_DIR="$(cd -- "${TARGET_INPUT}" && pwd)"

if [[ ! -f "${TARGET_DIR}/alire.toml" ]]; then
    printf "[ERROR] No alire.toml found in target crate directory: %s\n" "${TARGET_DIR}" >&2
    exit 1
fi

if ! command -v alr >/dev/null 2>&1; then
    printf "[ERROR] 'alr' (Alire >= 2.1.1) was not found on PATH.\n" >&2
    exit 1
fi

PYTHON_RUNNER=()
resolve_python_runner() {
    if command -v pixi >/dev/null 2>&1 && [[ -f "${REPO_ROOT}/pixi.toml" ]]; then
        PYTHON_RUNNER=(pixi run --manifest-path "${REPO_ROOT}/pixi.toml" python)
        return 0
    fi

    local candidate
    for candidate in python3.15 python3.14 python3 python; do
        if command -v "${candidate}" >/dev/null 2>&1; then
            if "${candidate}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 14) else 1)' >/dev/null 2>&1; then
                PYTHON_RUNNER=("${candidate}")
                return 0
            fi
        fi
    done

    printf "[ERROR] Neither Pixi (${REPO_ROOT}/pixi.toml) nor Python >= 3.14 was found on PATH.\n" >&2
    exit 1
}

resolve_python_runner

TMP_DIR="$(mktemp -d)"
cleanup() {
    rm -rf "${TMP_DIR}"
}
trap cleanup EXIT

WORK_DIR="${TMP_DIR}/crate"
mkdir -p "${WORK_DIR}"

cp -R "${TARGET_DIR}/." "${WORK_DIR}/"
rm -rf "${WORK_DIR}/alire" "${WORK_DIR}/alire.lock" "${WORK_DIR}/obj" \
       "${WORK_DIR}/lib" "${WORK_DIR}/bin" "${WORK_DIR}/config" \
       "${WORK_DIR}/tests/alire" "${WORK_DIR}/tests/alire.lock" "${WORK_DIR}/tests/obj" \
       "${WORK_DIR}/tests/lib" "${WORK_DIR}/tests/bin" "${WORK_DIR}/tests/config"

cd "${WORK_DIR}"

run_gnatformat_in_dir() {
    local crate_dir="$1"
    (
        cd "${crate_dir}"
        alr --non-interactive update >/dev/null
        shopt -s nullglob
        local gpr_files=(*.gpr)
        shopt -u nullglob
        if [[ "${#gpr_files[@]}" -eq 0 ]]; then
            printf "[ERROR] No .gpr project file found in %s\n" "${crate_dir}" >&2
            exit 1
        fi
        local gpr_file
        for gpr_file in "${gpr_files[@]}"; do
            alr --non-interactive exec -- gnatformat -P "${gpr_file}" --check
        done
    )
}

printf "==> [1/5] Checking Ada 2022 formatting via gnatformat (%s)\n" "$(alr --version)"
run_gnatformat_in_dir "${WORK_DIR}"
if [[ -d "${WORK_DIR}/tests" ]] && [[ -f "${WORK_DIR}/tests/alire.toml" ]]; then
    run_gnatformat_in_dir "${WORK_DIR}/tests"
fi

printf "==> [2/5] Building Ada 2022 crate (--validation) in isolated workspace\n"
alr --non-interactive build --validation -- -cargs -fstack-usage

printf "==> [3/5] Running hermetic AUnit + GNAT.Debug_Pools test suite\n"
alr --non-interactive test

HOST_OS="$(uname -s)"
DETECT_LEAKS="$( [[ "${HOST_OS}" == "Linux" ]] && echo 1 || echo 0 )"
SANITIZER_CRATE_DIR="${WORK_DIR}"
if [[ -d "${WORK_DIR}/tests" ]] && [[ -f "${WORK_DIR}/tests/alire.toml" ]]; then
    SANITIZER_CRATE_DIR="${WORK_DIR}/tests"
fi

run_sanitizer_pass() {
    local mode="$1"
    printf "==> [4/5] Building & running sanitizer pass (-XSANITIZER_MODE=%s on %s)\n" "${mode}" "${HOST_OS}"
    (
        cd "${SANITIZER_CRATE_DIR}"
        rm -rf "${SANITIZER_CRATE_DIR}/bin"
        alr --non-interactive build -- "-XSANITIZER_MODE=${mode}" -cargs -fstack-usage

        shopt -s nullglob
        local candidates=("${SANITIZER_CRATE_DIR}/bin"/*)
        shopt -u nullglob

        local executables=()
        local item
        for item in "${candidates[@]}"; do
            if [[ -f "${item}" ]] && [[ -x "${item}" ]]; then
                executables+=("${item}")
            fi
        done

        if [[ "${#executables[@]}" -gt 0 ]]; then
            local runner
            for runner in "${executables[@]}"; do
                if [[ "${mode}" == "tsan" ]]; then
                    TSAN_OPTIONS="halt_on_error=1:second_deadlock_stack=1" "${runner}"
                else
                    ASAN_OPTIONS="detect_leaks=${DETECT_LEAKS}:halt_on_error=1" \
                    UBSAN_OPTIONS="print_stacktrace=1:halt_on_error=1" \
                        "${runner}"
                fi
            done
        else
            if [[ "${mode}" == "tsan" ]]; then
                TSAN_OPTIONS="halt_on_error=1:second_deadlock_stack=1" \
                    alr --non-interactive run --skip-build
            else
                ASAN_OPTIONS="detect_leaks=${DETECT_LEAKS}:halt_on_error=1" \
                UBSAN_OPTIONS="print_stacktrace=1:halt_on_error=1" \
                    alr --non-interactive run --skip-build
            fi
        fi
    )
}

run_sanitizer_pass "asan_ubsan"
if [[ "${HOST_OS}" == "Linux" ]]; then
    run_sanitizer_pass "tsan"
fi

printf "==> [5/5] Auditing GPR hygiene, SAFETY comments, stack usage (.su), and C ABI (--strict)\n"
"${PYTHON_RUNNER[@]}" "${AUDIT_SCRIPT}" \
    --project-dir "${WORK_DIR}" \
    --strict

printf "[PASS] All 5 ISO Ada 2022 format, build, AUnit/Debug_Pools, sanitizer, and quality gates succeeded for %s\n" "${TARGET_DIR}"
