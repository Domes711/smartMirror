#!/bin/bash
# dev/pm2.sh — stands for pm2 on this machine. Knows only `restart`: it ends
# the mirror and dev/v1.sh starts it again.
set -euo pipefail
PID_FILE="$(dirname "${BASH_SOURCE[0]}")/var/mirror.pid"

if [ "${1:-}" != restart ]; then
  echo "only restart is supported" >&2
  exit 1
fi
if [ ! -s "$PID_FILE" ]; then
  echo "the mirror does not run, start it with dev/v1.sh" >&2
  exit 1
fi
old="$(cat "$PID_FILE")"
kill "$old"
for _ in $(seq 100); do
  new="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "$new" ] && [ "$new" != "$old" ]; then
    echo "restarted"
    exit 0
  fi
  sleep 0.1
done
echo "the mirror did not start again" >&2
exit 1
