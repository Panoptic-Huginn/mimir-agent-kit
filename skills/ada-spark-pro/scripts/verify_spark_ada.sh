#!/usr/bin/env bash
# ==============================================================================
# verify_spark_ada.sh - Isolated Alire Ada 2022 Build, GNATprove & Waiver Gate
#
# Usage:
#   ./skills/ada-spark-pro/scripts/verify_spark_ada.sh [target-crate-dir]
#
# Stages the target Alire crate (default: skills/ada-spark-pro/examples) into an
# isolated temporary directory so the Git working tree stays 100% clean, runs
# validation compilation + GNATprove Silver/Gold proof, and audits proof/waiver
# hygiene via audit_spark_proofs.py --strict under Python >= 3.14 (Pixi 3.15).
# ==============================================================================

set -euo pipefail

SOURCE="${BASH_SOURCE[0]:-$0}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${SOURCE}")" && pwd)"
DEFAULT_CRATE_DIR="$(cd -- "${SCRIPT_DIR}/../examples" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/../../.." && pwd)"
AUDIT_SCRIPT="${SCRIPT_DIR}/audit_spark_proofs.py"

usage() {
    cat <<EOF
Usage: $(basename "$0") [target-crate-dir]

Stages target-crate-dir (default: ${DEFAULT_CRATE_DIR}) into an isolated
temporary workspace and executes:
  1. Alire toolchain check (alr >= 2.1)
  2. Validation compilation (alr --non-interactive build --validation)
  3. Silver/Gold formal proof (alr --non-interactive gnatprove --level=2 --checks-as-errors=on --proof-warnings=on --warnings=error --report=all -j0)
  4. Proof & waiver audit (audit_spark_proofs.py --project-dir <tmp> --strict)
EOF
}

if [[ "${1:-}" == "-h" ]] || [[ "${1:-}" == "--help" ]]; then
    usage
    exit 0
fi

if [[ -d "${HOME:-}/.local/bin" ]]; then
    export PATH="${HOME}/.local/bin:${PATH}"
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
    printf "[ERROR] 'alr' (Alire >= 2.1) was not found on PATH.\n" >&2
    exit 1
fi

PYTHON_RUNNER=()
resolve_python_314() {
    if command -v pixi >/dev/null 2>&1 && [[ -f "${REPO_ROOT}/pixi.toml" ]]; then
        PYTHON_RUNNER=(pixi run --frozen --manifest-path "${REPO_ROOT}/pixi.toml" -x python)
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

resolve_python_314

TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/verify-spark-ada.XXXXXX")"
cleanup() {
    rm -rf "${TMP_DIR}"
}
trap cleanup EXIT

WORK_DIR="${TMP_DIR}/crate"
mkdir -p "${WORK_DIR}"

# Copy source manifest, GPR, pragmas, and src/ without polluting or copying build caches
cp -R "${TARGET_DIR}/." "${WORK_DIR}/"
rm -rf "${WORK_DIR}/alire" "${WORK_DIR}/alire.lock" "${WORK_DIR}/obj" \
       "${WORK_DIR}/lib" "${WORK_DIR}/bin" "${WORK_DIR}/config"

printf "==> [1/4] Checking Alire toolchain (%s)\n" "$(alr --version)"
cd "${WORK_DIR}"

printf "==> [2/4] Building SPARK Ada 2022 crate (--validation) in isolated workspace\n"
alr --non-interactive build --validation

printf "==> [3/4] Running GNATprove Silver/Gold deductive verification\n"
alr --non-interactive gnatprove \
    --level=2 \
    --checks-as-errors=on \
    --proof-warnings=on \
    --warnings=error \
    --report=all \
    -j0

printf "==> [4/4] Auditing GNATprove SARIF/out artifacts and SPARK waivers (--strict)\n"
"${PYTHON_RUNNER[@]}" "${AUDIT_SCRIPT}" \
    --project-dir "${WORK_DIR}" \
    --strict

printf "[PASS] All SPARK 2014 / Ada 2022 build, proof, and waiver gates succeeded for %s\n" "${TARGET_DIR}"
