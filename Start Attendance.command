#!/bin/zsh
cd "$(dirname "$0")" || exit 1
url=http://127.0.0.1:5055
if curl -fsS "$url/" 2>/dev/null | grep -q 'Presence'; then
  open "$url"
  exit 0
fi
if [[ ! -x .venv/bin/python ]]; then
  python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt || exit 1
fi
(
  for attempt in {1..60}; do
    if curl -fsS "$url/" >/dev/null 2>&1; then
      open "$url"
      break
    fi
    sleep 0.5
  done
) &
exec .venv/bin/python app.py
