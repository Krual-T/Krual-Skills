#!/usr/bin/env bash
set -euo pipefail

PERIOD="${1:-}"
shift || true
ARGS=()
case "$PERIOD" in
  archive-day) COMMAND="archive-day"; [[ $# -eq 0 ]] || { [[ "$1" == --* ]] && ARGS=("$@") || ARGS=(--date "$1" "${@:2}"); } ;;
  harvest-meetings) COMMAND="harvest-meetings"; [[ $# -eq 0 ]] || { [[ "$1" == --* ]] && ARGS=("$@") || ARGS=(--now "$1" "${@:2}"); } ;;
  prep-meeting) COMMAND="prep-meeting"; [[ $# -eq 0 ]] || { [[ "$1" == --* ]] && ARGS=("$@") || ARGS=(--now "$1" "${@:2}"); } ;;
  bundle-prep) COMMAND="bundle-prep"; [[ $# -eq 0 ]] || { [[ "$1" == --* ]] && ARGS=("$@") || ARGS=(--now "$1" "${@:2}"); } ;;
  prep-week) COMMAND="prep-week"; [[ $# -eq 0 ]] || { [[ "$1" == --* ]] && ARGS=("$@") || ARGS=(--cutoff "$1" "${@:2}"); } ;;
  bundle-week) COMMAND="bundle-week"; [[ $# -eq 0 ]] || { [[ "$1" == --* ]] && ARGS=("$@") || ARGS=(--cutoff "$1" "${@:2}"); } ;;
  bundle-month|bundle-year) COMMAND="$PERIOD"; ARGS=("$@") ;;
  day|report-day) COMMAND="report-day"; [[ $# -eq 0 ]] || { [[ "$1" == --* ]] && ARGS=("$@") || ARGS=(--date "$1" "${@:2}"); } ;;
  week|report-week) COMMAND="report-week"; [[ $# -eq 0 ]] || { [[ "$1" == --* ]] && ARGS=("$@") || ARGS=(--week "$1" "${@:2}"); } ;;
  show-week|plan-mneme-week|publish-week|plan-mneme-month|publish-month|plan-mneme-year|publish-year) COMMAND="$PERIOD"; ARGS=("$@") ;;
  *) echo "usage: $0 archive-day [YYYY-MM-DD|--date ...] | harvest-meetings [ISO|--lookback-hours ...] | bundle-prep [--now ISO] | prep-meeting [ISO] | bundle-week [--cutoff ISO] | prep-week [ISO] | bundle-month | bundle-year | show-week ..." >&2; exit 2 ;;
esac

SCRIPT_DIR="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "${PERIODIC_REVIEW_WORKSPACE:-}" ]]; then
  WORKSPACE_ROOT="$(cd -P "$PERIODIC_REVIEW_WORKSPACE" && pwd)"
elif [[ -f "$PWD/review.config.yaml" || -d "$PWD/memory" ]]; then
  WORKSPACE_ROOT="$(cd -P "$PWD" && pwd)"
else
  LOGICAL_DIR="$(cd -L "$(dirname "${BASH_SOURCE[0]}")" && pwd -L)"
  WORKSPACE_ROOT="$(git -C "$LOGICAL_DIR" rev-parse --show-toplevel 2>/dev/null || cd -P "$PWD" && pwd)"
fi
cd "$WORKSPACE_ROOT"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$HOME/.npm-global/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
umask 077

if [[ -n "${PERIODIC_REVIEW_PYTHON:-}" ]]; then
  exec "$PERIODIC_REVIEW_PYTHON" "$SCRIPT_DIR/review_cycle.py" "$COMMAND" "${ARGS[@]}"
elif [[ -x "$WORKSPACE_ROOT/.venv/bin/python" ]] && "$WORKSPACE_ROOT/.venv/bin/python" -c "import yaml" 2>/dev/null; then
  exec "$WORKSPACE_ROOT/.venv/bin/python" "$SCRIPT_DIR/review_cycle.py" "$COMMAND" "${ARGS[@]}"
elif command -v uv >/dev/null 2>&1 && [[ -f "$WORKSPACE_ROOT/pyproject.toml" ]]; then
  exec uv run --project "$WORKSPACE_ROOT" python "$SCRIPT_DIR/review_cycle.py" "$COMMAND" "${ARGS[@]}"
else
  exec python3 "$SCRIPT_DIR/review_cycle.py" "$COMMAND" "${ARGS[@]}"
fi
