#!/usr/bin/env bash
# ==============================================================================
# verify_go_modern.sh - Go 1.27.4+ Modernization, Race, Benchmark & Multi-Arch Gate
#
# Usage:
#   ./skills/go-pro/scripts/verify_go_modern.sh [target-module-dir]
#
# Defaults to skills/go-pro/examples relative to this script. Resolves `go`
# directly when Go >= 1.27.4 is on PATH, or falls back seamlessly to
# `pixi exec --spec "go-cgo>=1.27.4" --` when Pixi is installed.
# ==============================================================================

set -euo pipefail

SOURCE="${BASH_SOURCE[0]:-$0}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${SOURCE}")" && pwd)"
DEFAULT_TARGET_DIR="$(cd -- "${SCRIPT_DIR}/../examples" && pwd)"

usage() {
    cat <<EOF
Usage: $(basename "$0") [target-module-dir]

Runs the Go 1.27.4+ verification gate on target-module-dir
(default: ${DEFAULT_TARGET_DIR}):
  a) Go >= 1.27.4 compiler version gate
  b) gofmt -l zero-diff formatting gate
  c) Legacy anti-pattern & prose scan (no empty-interface literals, no legacy b.N loops, no U+2014 em-dashes)
  d) go vet ./... static analysis gate
  e) go fix -diff ./... zero-diff Go 1.27 modernizer gate
  f) go test -race -count=1 ./... race-detector test gate
  g) go test -run=^$ -bench=. -benchtime=1x ./... benchmark smoke gate
  h) CGO_ENABLED=0 multi-arch build gate (linux/amd64, linux/arm64, linux/riscv64 RVA23, darwin/arm64, darwin/amd64)
EOF
}

if [[ "${1:-}" == "-h" ]] || [[ "${1:-}" == "--help" ]]; then
    usage
    exit 0
fi

TARGET_INPUT="${1:-${DEFAULT_TARGET_DIR}}"
if [[ ! -d "${TARGET_INPUT}" ]]; then
    printf "[ERROR] Target directory does not exist: %s\n" "${TARGET_INPUT}" >&2
    exit 1
fi
TARGET_DIR="$(cd -- "${TARGET_INPUT}" && pwd)"

if [[ ! -f "${TARGET_DIR}/go.mod" ]]; then
    printf "[ERROR] No go.mod found in target directory: %s\n" "${TARGET_DIR}" >&2
    exit 1
fi

parse_go_semver() {
    local raw="$1"
    if [[ "${raw}" =~ go([0-9]+)\.([0-9]+)(\.([0-9]+))? ]]; then
        local major="${BASH_REMATCH[1]}"
        local minor="${BASH_REMATCH[2]}"
        local patch="${BASH_REMATCH[4]:-0}"
        printf "%d %d %d\n" "${major}" "${minor}" "${patch}"
        return 0
    fi
    return 1
}

version_ge_1_27_4() {
    local major minor patch
    read -r major minor patch <<< "$1"
    if (( major > 1 )); then
        return 0
    fi
    if (( major < 1 )); then
        return 1
    fi
    if (( minor > 27 )); then
        return 0
    fi
    if (( minor < 27 )); then
        return 1
    fi
    (( patch >= 4 ))
}

GO_RUNNER=()
resolve_toolchain() {
    if command -v go >/dev/null 2>&1; then
        local host_ver parsed
        host_ver="$(GOTOOLCHAIN=local go version 2>/dev/null || true)"
        if parsed="$(parse_go_semver "${host_ver}")" && version_ge_1_27_4 "${parsed}"; then
            GO_RUNNER=()
            return 0
        fi
    fi

    if command -v pixi >/dev/null 2>&1; then
        GO_RUNNER=(pixi exec --spec "go-cgo>=1.27.4" --)
        return 0
    fi

    printf "[ERROR] Neither Go >= 1.27.4 nor 'pixi' was found on PATH.\n" >&2
    printf "Install Pixi (https://pixi.sh) or Go >= 1.27.4 to run this gate.\n" >&2
    exit 1
}

run_tool() {
    if (( ${#GO_RUNNER[@]} > 0 )); then
        GOTOOLCHAIN="${GOTOOLCHAIN:-local}" "${GO_RUNNER[@]}" "$@"
    else
        GOTOOLCHAIN="${GOTOOLCHAIN:-local}" "$@"
    fi
}

resolve_toolchain
cd "${TARGET_DIR}"

printf "==> [a/h] Checking Go >= 1.27.4 toolchain in %s\n" "${TARGET_DIR}"
RAW_GO_VERSION="$(run_tool go version)"
if ! PARSED_VER="$(parse_go_semver "${RAW_GO_VERSION}")" || ! version_ge_1_27_4 "${PARSED_VER}"; then
    printf "[FAIL] Go >= 1.27.4 is required, got: %s\n" "${RAW_GO_VERSION}" >&2
    exit 1
fi
printf "    Resolved: %s\n" "${RAW_GO_VERSION}"

GO_FILES=()
while IFS= read -r -d '' file; do
    GO_FILES+=("${file}")
done < <(
    find . \( -name .pixi -o -name .git -o -name vendor \) -prune \
        -o -type f -name '*.go' -print0
)
if (( ${#GO_FILES[@]} == 0 )); then
    printf "[FAIL] No .go source files found under %s\n" "${TARGET_DIR}" >&2
    exit 1
fi

printf "==> [b/h] Checking canonical gofmt formatting (%d files)\n" "${#GO_FILES[@]}"
UNFORMATTED="$(run_tool gofmt -l "${GO_FILES[@]}")"
if [[ -n "${UNFORMATTED}" ]]; then
    printf "[FAIL] Unformatted Go files detected (run 'gofmt -w'):\n%s\n" "${UNFORMATTED}" >&2
    exit 1
fi

printf "==> [c/h] Scanning for legacy anti-patterns and forbidden punctuation\n"
scan_go_legacy_pattern() {
    local mode="$1"
    local backtick
    backtick="$(printf '\140')"
    shift
    awk -v sq="'" -v bt="${backtick}" -v mode="${mode}" '
    FNR == 1 {
        in_block = 0
        in_raw = 0
    }
    {
        line = $0
        cleaned = ""
        in_str = 0
        in_rune = 0
        i = 1
        n = length(line)
        while (i <= n) {
            ch = substr(line, i, 1)
            two = substr(line, i, 2)
            if (in_block) {
                if (two == "*/") {
                    in_block = 0
                    cleaned = cleaned " "
                    i += 2
                } else {
                    i++
                }
                continue
            }
            if (in_raw) {
                if (ch == bt) {
                    in_raw = 0
                    cleaned = cleaned " "
                }
                i++
                continue
            }
            if (in_str) {
                if (ch == "\\") {
                    i += 2
                    continue
                }
                if (ch == "\"") {
                    in_str = 0
                    cleaned = cleaned " "
                }
                i++
                continue
            }
            if (in_rune) {
                if (ch == "\\") {
                    i += 2
                    continue
                }
                if (ch == sq) {
                    in_rune = 0
                    cleaned = cleaned " "
                }
                i++
                continue
            }
            if (two == "//") {
                break
            }
            if (two == "/*") {
                in_block = 1
                cleaned = cleaned " "
                i += 2
                continue
            }
            if (ch == bt) {
                in_raw = 1
                cleaned = cleaned " "
                i++
                continue
            }
            if (ch == "\"") {
                in_str = 1
                cleaned = cleaned " "
                i++
                continue
            }
            if (ch == sq) {
                in_rune = 1
                cleaned = cleaned " "
                i++
                continue
            }
            cleaned = cleaned ch
            i++
        }
        if (mode == "iface" && cleaned ~ /(^|[^[:alnum:]_])interface[[:space:]]*\{[[:space:]]*\}/) {
            printf "%s:%d: %s\n", FILENAME, FNR, $0
        } else if (mode == "bench" && cleaned ~ /(^|[^[:alnum:]_])for[[:space:]].*([^[:alnum:]_]|^)b\.N([^[:alnum:]_]|$)/) {
            printf "%s:%d: %s\n", FILENAME, FNR, $0
        }
    }
    ' "$@"
}

# 1. Detect legacy empty-interface syntax outside Go comments and string literals (prefer `any`).
LEGACY_IFACE="$(scan_go_legacy_pattern "iface" "${GO_FILES[@]}")"
if [[ -n "${LEGACY_IFACE}" ]]; then
    printf "[FAIL] Legacy empty-interface type found outside comments (use 'any'):\n%s\n" "${LEGACY_IFACE}" >&2
    exit 1
fi

# 2. Detect legacy b.N benchmark loops in *_test.go files outside comments and string literals (prefer `for b.Loop()`).
TEST_GO_FILES=()
while IFS= read -r -d '' file; do
    TEST_GO_FILES+=("${file}")
done < <(
    find . \( -name .pixi -o -name .git -o -name vendor \) -prune \
        -o -type f -name '*_test.go' -print0
)
if (( ${#TEST_GO_FILES[@]} > 0 )); then
    LEGACY_BENCH="$(scan_go_legacy_pattern "bench" "${TEST_GO_FILES[@]}")"
    if [[ -n "${LEGACY_BENCH}" ]]; then
        printf "[FAIL] Legacy b.N benchmark loop detected in _test.go (use 'for b.Loop()'):\n%s\n" "${LEGACY_BENCH}" >&2
        exit 1
    fi
fi

# 3. Detect UTF-8 U+2014 em-dash bytes (0xE2 0x80 0x94) across module text files.
EM_DASH_BYTES=$'\xe2\x80\x94'
EM_DASH_HITS="$(
    find . \( -name .pixi -o -name .git -o -name vendor \) -prune \
        -o -type f -exec env LC_ALL=C grep -IHnF "${EM_DASH_BYTES}" {} + || true
)"
if [[ -n "${EM_DASH_HITS}" ]]; then
    printf "[FAIL] Forbidden U+2014 em-dash character detected:\n%s\n" "${EM_DASH_HITS}" >&2
    exit 1
fi

printf "==> [d/h] Running go vet ./...\n"
run_tool go vet ./...

printf "==> [e/h] Running go fix -diff ./... modernizer check\n"
FIX_DIFF="$(run_tool go fix -diff ./...)"
if [[ -n "${FIX_DIFF}" ]]; then
    printf "[FAIL] go fix -diff reported pending modernizations:\n%s\n" "${FIX_DIFF}" >&2
    exit 1
fi

printf "==> [f/h] Running go test -race -count=1 ./...\n"
CGO_ENABLED=1 run_tool go test -race -count=1 ./...

printf "==> [g/h] Running benchmark smoke gate (go test -run=^$ -bench=. -benchtime=1x ./...)\n"
run_tool go test -run='^$' -bench=. -benchtime=1x ./...

printf "==> [h/h] Running CGO_ENABLED=0 multi-architecture compilation gate\n"
MAIN_PKGS="$(run_tool go list -f '{{if eq .Name "main"}}{{.ImportPath}}{{end}}' ./...)"
BUILD_OUT_DIR=""
if [[ -n "${MAIN_PKGS}" ]]; then
    BUILD_OUT_DIR="$(mktemp -d "${TMPDIR:-/tmp}/verify-go-modern.XXXXXX")"
    cleanup() {
        rm -rf "${BUILD_OUT_DIR}"
    }
    trap cleanup EXIT
fi

TARGETS=(
    "linux amd64 -"
    "linux arm64 -"
    "linux riscv64 rva23u64"
    "darwin arm64 -"
    "darwin amd64 -"
)

for entry in "${TARGETS[@]}"; do
    read -r goos goarch goriscv64 <<< "${entry}"
    build_args=(./...)
    if [[ -n "${BUILD_OUT_DIR}" ]]; then
        target_dir="${BUILD_OUT_DIR}/${goos}-${goarch}"
        mkdir -p "${target_dir}"
        build_args=(-o "${target_dir}/" ./...)
    fi

    if [[ "${goriscv64}" != "-" ]]; then
        printf "    Building CGO_ENABLED=0 GOOS=%s GOARCH=%s GORISCV64=%s\n" "${goos}" "${goarch}" "${goriscv64}"
        CGO_ENABLED=0 GOOS="${goos}" GOARCH="${goarch}" GORISCV64="${goriscv64}" \
            run_tool go build "${build_args[@]}"
    else
        printf "    Building CGO_ENABLED=0 GOOS=%s GOARCH=%s\n" "${goos}" "${goarch}"
        CGO_ENABLED=0 GOOS="${goos}" GOARCH="${goarch}" \
            run_tool go build "${build_args[@]}"
    fi
done

printf "[PASS] All Go 1.27.4+ verification gates succeeded for %s\n" "${TARGET_DIR}"
