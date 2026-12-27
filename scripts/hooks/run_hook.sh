#!/bin/sh
# Fast fail-safe POSIX launcher for mimir-agent-kit PreToolUse hooks.
# Prefers pre-installed Pixi Python 3.15 (<20 ms startup) with frozen pixi and
# Python >= 3.14 fallbacks, and exit-0 fail-open safety if no compatible
# interpreter or materialized environment is available.
set -u

SCRIPT_DIR="$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(CDPATH='' cd -- "$SCRIPT_DIR/../.." && pwd)"
if [ -n "${PLUGIN_ROOT:-}" ] && [ -d "$PLUGIN_ROOT" ]; then
  ROOT="$PLUGIN_ROOT"
else
  ROOT="$REPO_ROOT"
fi

TARGET="${1:-$ROOT/scripts/hooks/git_github_guard.py}"
if [ $# -gt 0 ]; then
  shift
fi

case "$TARGET" in
  ./*) TARGET="$ROOT/${TARGET#./}" ;;
  /*) ;;
  *) TARGET="$ROOT/$TARGET" ;;
esac

if [ -x "$ROOT/.pixi/envs/default/bin/python" ]; then
  exec "$ROOT/.pixi/envs/default/bin/python" "$TARGET" "$@"
fi

if command -v pixi >/dev/null 2>&1 && [ -f "$ROOT/pixi.toml" ]; then
  if pixi run --frozen --manifest-path "$ROOT/pixi.toml" -x python "$TARGET" "$@"; then
    exit 0
  fi
fi

if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 14) else 1)' >/dev/null 2>&1; then
  if python3 "$TARGET" "$@"; then
    exit 0
  fi
fi

printf '%s\n' '{"decision": "allow"}'
exit 0
