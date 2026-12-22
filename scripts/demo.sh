#!/usr/bin/env bash
# The demo without Docker (plan P-57, docs/demo-runbook.md), with uv on macOS or Linux.
#
#   scripts/demo.sh start   stop anything it started, reset the demo folder, start the
#                           runner, the web app (:8000, P-61) and, when .env has the bot's
#                           CLIENT_ID, the Agent in Teams (P-71)
#   scripts/demo.sh stop    stop them
#   scripts/demo.sh answers agree|disputed|related [CASE]
#                                 sign the case's open adjudicator reviews with a prepared
#                                 answer set, in the demo's folder (Flow 3, P-52, P-60);
#                                 CASE defaults to DEMO01-0001
#
# The demo lives in its own folder, data/demo by default (DEMO_DIR=... to change), so
# starting over never touches ./data. Settings and secrets come from .env (NOTIFY_CHANNELS,
# SMTP_*, TEAMS_*, CLIENT_*, TENANT_ID, ANTHROPIC_API_KEY). The Quality Check agents run in
# replay mode (no API calls, the same answers every run). The Agent (P-58) has its own
# mode: ADJUD_AGENT_MODE from .env if set, else live when .env has an ANTHROPIC_API_KEY,
# else off (the Agent then answers with the person's tasks and links, written by code).
# Start it no more than 3 minutes before presenting: the runner imports the queued AE
# file by itself 5 minutes after it starts, and the demo opens with that import.
set -euo pipefail

cd "$(dirname "$0")/.."
DEMO_DIR="${DEMO_DIR:-data/demo}"
PIDS="$DEMO_DIR/demo.pids"
export ADJUD_DATA_DIR="$DEMO_DIR" ADJUD_AI_MODE=replay

# The Agent's AI mode. Reads only the ADJUD_AGENT_MODE line of .env and prints only
# the mode; the API key is only tested for being set, never read out.
agent_mode() {
  local mode
  mode=$(grep -E '^ADJUD_AGENT_MODE=' .env | tail -n 1 | cut -d= -f2- | tr -d "\"' \r" | tr '[:upper:]' '[:lower:]' || true)
  if [[ -z "$mode" ]]; then
    if grep -q '^ANTHROPIC_API_KEY=.' .env; then mode=live; else mode=off; fi
  fi
  case "$mode" in
    off | replay | live) ;;
    *) echo "warning: ADJUD_AGENT_MODE in .env is not off, replay or live: the Agent is off" >&2
       mode=off ;;
  esac
  echo "$mode"
}

stop() {
  if [[ -f "$PIDS" ]]; then
    while read -r pid; do kill "$pid" 2>/dev/null || true; done < "$PIDS"
    rm -f "$PIDS"
    sleep 2
  fi
}

start() {
  [[ -f .env ]] || { echo "No .env: copy .env.example and fill it in"; exit 1; }
  stop
  ADJUD_AGENT_MODE="$(agent_mode)"
  export ADJUD_AGENT_MODE  # exported values win over .env's in uv run --env-file
  # `mailpit` is Mailpit's name inside Docker; outside it, Mailpit is on this machine
  if grep -qE '^SMTP_HOST=mailpit\s*$' .env; then export SMTP_HOST=localhost; fi
  # Links in Teams and e-mail open the web app, unless .env names another address
  grep -qE '^APP_BASE_URL=.' .env || export APP_BASE_URL=http://localhost:8000
  [[ -f web/dist/index.html ]] || (cd web && npm ci --no-audit --no-fund && npm run build)
  uv run python -m tools.reset_demo --preload
  mkdir -p "$DEMO_DIR/logs"
  run=(uv run --env-file .env)
  nohup "${run[@]}" python -m adjud.runner > "$DEMO_DIR/logs/runner.log" 2>&1 &
  echo $! >> "$PIDS"
  nohup "${run[@]}" python -m adjud.api > "$DEMO_DIR/logs/web.log" 2>&1 &
  echo $! >> "$PIDS"
  if grep -q '^CLIENT_ID=.' .env; then
    nohup "${run[@]}" python -m adjud.teams_app > "$DEMO_DIR/logs/teams.log" 2>&1 &
    echo $! >> "$PIDS"
  fi
  for _ in $(seq 60); do curl -s localhost:8000/api/session/people > /dev/null && break; sleep 1; done
  curl -s localhost:8000/api/session/people > /dev/null || { echo "The web app did not start: see $DEMO_DIR/logs/web.log"; exit 1; }
  echo "Ready: web app http://localhost:8000 · logs $DEMO_DIR/logs"
  echo "The Agent's AI mode: $ADJUD_AGENT_MODE (set ADJUD_AGENT_MODE in .env to change)"
  echo "Import as the Data Manager within 5 minutes, or the runner imports by itself."
}

answers() {
  local scenario="${1:-}" case_id="${2:-DEMO01-0001}"
  [[ -n "$scenario" ]] || { echo "usage: $0 answers agree|disputed|related [CASE]"; exit 2; }
  uv run python -m tools.make_flow3_fixtures --apply "$scenario" --case "$case_id"
}

case "${1:-}" in
  start) start ;;
  stop) stop; echo "Stopped." ;;
  answers) shift; answers "$@" ;;
  *) echo "usage: $0 start|stop|answers agree|disputed|related [CASE]"; exit 2 ;;
esac
