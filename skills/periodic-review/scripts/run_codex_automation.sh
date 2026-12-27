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

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(git -C "$SCRIPT_DIR" rev-parse --show-toplevel 2>/dev/null || dirname "$(dirname "$SCRIPT_DIR")")"
cd "$REPO_ROOT"
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$HOME/.npm-global/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
umask 077
PYTHON_BIN="${PERIODIC_REVIEW_PYTHON:-python3}"
exec "$PYTHON_BIN" "$SCRIPT_DIR/review_cycle.py" "$COMMAND" "${ARGS[@]}"
