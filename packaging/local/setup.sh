#!/bin/bash
# One-time setup on a Mac (Apple Silicon), no admin rights needed. Run it from Terminal:
#     bash setup.sh
# It installs Python 3.12 and the app's pinned packages into your user folder, checks the
# install and loads the synthetic test data. Needs internet the first time.
set -u
cd "$(dirname "$0")" || exit 1
HERE="$(pwd)"
mkdir -p logs
LOG="$HERE/logs/setup.log"
VENV="$HOME/.adjudication-test/venv"

fail() {
  echo
  echo "PROBLEM: $1"
  echo "Setup did not finish. Send the file logs/setup.log with your report."
  exit 1
}

echo "Adjudication test build: setup" | tee -a "$LOG"
date >> "$LOG"

if [ "$(uname -s)" != "Darwin" ]; then fail "this script is for macOS. On Windows run setup.cmd."; fi
if [ "$(uname -m)" != "arm64" ]; then
  fail "this build needs a Mac with Apple Silicon (M1 or later); this Mac has an Intel chip."
fi

# Files from a downloaded zip are quarantined by macOS; clear that for this folder only.
xattr -dr com.apple.quarantine "$HERE" 2>/dev/null
chmod +x bin/macos/uv start.command 2>/dev/null

export UV_PROJECT_ENVIRONMENT="$VENV"
export UV_PYTHON_PREFERENCE=only-managed  # uv's own Python 3.12, not one already on the Mac
export UV_NO_PROGRESS=1

echo "1/3 Installing Python 3.12 and the app's packages (a few minutes, about 700 MB) ..."
if ! bin/macos/uv sync --project app --frozen --no-dev --no-install-project >> "$LOG" 2>&1; then
  tail -n 15 "$LOG"
  fail "installing the packages failed. Check the internet connection (github.com and pypi.org must be reachable), then run setup again."
fi

echo "2/3 Checking the install ..."
"$VENV/bin/python" app/launcher.py check 2>&1 | tee -a "$LOG"
[ "${PIPESTATUS[0]}" -eq 0 ] || fail "the install check failed."

echo "3/3 Loading the synthetic test data ..."
"$VENV/bin/python" app/launcher.py seed 2>&1 | tee -a "$LOG"
[ "${PIPESTATUS[0]}" -eq 0 ] || fail "loading the test data failed."

echo
echo "Setup finished. To start the app, double-click start.command in this folder."
