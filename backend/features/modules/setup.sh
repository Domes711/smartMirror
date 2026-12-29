#!/bin/bash
# setup.sh — modules feature (installing modules, their descriptions and pictures).
#
# The systemd unit is installed from modules.service, a template with
# placeholders (__USER__, __GROUP__, __BACKEND_DIR__, __PYTHON__) substituted
# below — not generated from scratch like shared/setup-lib.sh's install_unit.
set -e
. "$(cd "$(dirname "$0")/../../shared" && pwd)/setup-lib.sh"

echo "── modules ──"

pip_install paho-mqtt

FEATURE_DIR="$(cd "$(dirname "$0")" && pwd)"
echo "▸ Installing modules.service…"
sed \
  -e "s|__USER__|${RUN_USER}|g" \
  -e "s|__GROUP__|${RUN_GROUP}|g" \
  -e "s|__BACKEND_DIR__|${BACKEND_DIR}|g" \
  -e "s|__PYTHON__|${PY}|g" \
  "$FEATURE_DIR/modules.service" | sudo tee /etc/systemd/system/modules.service >/dev/null
sudo systemctl daemon-reload

enable_unit modules
systemctl status --no-pager --lines=0 modules || true

echo
echo "✓ Modules installed (unit: modules)."
