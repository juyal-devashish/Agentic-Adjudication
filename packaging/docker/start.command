#!/bin/bash
# Start the app on a Mac: double-click this file. Docker Desktop must be running.
# The first time it asks for the Claude API key and saves it in .env in this folder.
cd "$(dirname "$0")" || exit 1

fail() {
  echo
  echo "PROBLEM: $1"
  echo
  read -n 1 -s -r -p "Press any key to close this window."
  echo
  exit 1
}

command -v docker >/dev/null 2>&1 || fail "Docker is not installed. Install Docker Desktop first (see README-TESTERS.md)."
docker info >/dev/null 2>&1 || fail "Docker Desktop is not running. Open Docker Desktop, wait until it says it is running, then try again."

if [ ! -f .env ]; then
  echo "The Claude API key is needed once. It is saved in the file .env in this folder."
  read -r -s -p "Paste the key here and press Enter (it is not shown): " KEY
  echo
  KEY="$(printf '%s' "$KEY" | tr -d '[:space:]')"
  case "$KEY" in
    sk-ant-?*) ;;
    *) fail "That does not look like a Claude API key: it should start with sk-ant-. Run this file again." ;;
  esac
  (umask 077 && printf 'ANTHROPIC_API_KEY=%s\n' "$KEY" > .env)
fi
grep -qE '^ANTHROPIC_API_KEY=sk-ant-[^[:space:]]+' .env \
  || fail "The file .env has no Claude API key. Put it after ANTHROPIC_API_KEY= on one line, or delete .env and run this file again."

PORT="$(sed -n 's/^WEB_PORT=\([0-9][0-9]*\).*/\1/p' .env | head -n 1)"
URL="http://localhost:${PORT:-8000}"

echo "Starting the app. The first start builds it and takes several minutes; later starts take seconds."
docker compose up -d --build || fail "The app did not start. Send the text above with your report."

echo "Waiting for the app to answer at $URL ..."
for _ in $(seq 1 90); do
  if curl -sf "$URL/api/session/people" >/dev/null 2>&1; then
    echo
    echo "The app is running at $URL"
    echo "Sign in as any person in the list. The password is: demo"
    echo "The app keeps running when you close this window. To stop it, see README-TESTERS.md."
    open "$URL"
    echo
    read -n 1 -s -r -p "Press any key to close this window."
    echo
    exit 0
  fi
  sleep 2
done
fail "The app did not answer at $URL. Send a screenshot of this window with your report."
