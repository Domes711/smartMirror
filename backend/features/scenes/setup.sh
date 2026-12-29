#!/bin/bash
# setup.sh — scenes feature (files with scenes and modules for the mirror).
#
# The systemd unit is installed from scenes.service, a template with
# placeholders (__USER__, __GROUP__, __BACKEND_DIR__, __PYTHON__) substituted
# below.
set -e
. "$(cd "$(dirname "$0")/../../shared" && pwd)/setup-lib.sh"

echo "── scenes ──"
pip_install paho-mqtt

FEATURE_DIR="$(cd "$(dirname "$0")" && pwd)"
echo "▸ Installing scenes.service…"
sed \
  -e "s|__USER__|${RUN_USER}|g" \
  -e "s|__GROUP__|${RUN_GROUP}|g" \
  -e "s|__BACKEND_DIR__|${BACKEND_DIR}|g" \
  -e "s|__PYTHON__|${PY}|g" \
  "$FEATURE_DIR/scenes.service" | sudo tee /etc/systemd/system/scenes.service >/dev/null
sudo systemctl daemon-reload

enable_unit scenes
systemctl status --no-pager --lines=0 scenes || true

echo
echo "✓ Scenes installed (unit: scenes)."
