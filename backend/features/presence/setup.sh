#!/bin/bash
# setup.sh — presence feature (combines radar + distance into one
# smartmirror/global/presence verdict — see combiner.py).
#
# No hardware of its own — pure MQTT glue, so no pip deps beyond the shared
# paho-mqtt the root setup.sh already installs.
set -e
. "$(cd "$(dirname "$0")/../../shared" && pwd)/setup-lib.sh"

echo "── presence ──"

install_unit presence "Smart Mirror combined presence (radar + distance)" "features.presence.daemon"
enable_unit presence
systemctl status --no-pager --lines=0 presence || true

echo
echo "✓ Presence combiner installed (unit: presence)."
