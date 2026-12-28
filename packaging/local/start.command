#!/bin/bash
# Start the app on a Mac: double-click this file. Keep its window open while you test.
cd "$(dirname "$0")" || exit 1
VENV="$HOME/.adjudication-test/venv"
if [ ! -x "$VENV/bin/python" ]; then
  echo "PROBLEM: the app is not installed yet. Run setup first (see README-TESTERS.md)."
  read -r -p "Press Enter to close." _
  exit 1
fi
"$VENV/bin/python" app/launcher.py start
status=$?
if [ $status -ne 0 ]; then
  echo
  read -r -p "The app stopped. Press Enter to close this window." _
fi
exit $status
