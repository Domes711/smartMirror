#!/bin/bash
# dev/v1.sh — the new version on this machine: its broker, every feature that
# is already finished and the dev app, a page for trying them out. The old version is started by dev/run.sh, both can
# run at once.
#
#   dev/v1.sh                      start everything, Ctrl+C stops it
#   dev/v1.sh watch                print all messages
#   dev/v1.sh pub <topic> <json>   send one message
#   dev/v1.sh run <command…>       run a command with access to the broker,
#                                  `python` is the one with the dependencies
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
VAR_DIR="dev/var"
LOG_DIR="dev/logs/v1"
MIRROR_PID_FILE="$VAR_DIR/mirror.pid"
PASSWORD_FILE="$VAR_DIR/mqtt-password"
HASHED_FILE="$VAR_DIR/mosquitto.passwd"
VENV_DIR="$PWD/dev/.venv"

# Finished features, added step by step.
FEATURES=(data radar distance presence display camera mic speaker scenes modules ai_modules gateway)

ensure_password() {
  if [ -s "$PASSWORD_FILE" ] && [ -s "$HASHED_FILE" ]; then return; fi
  mkdir -p "$VAR_DIR"
  (
    umask 077
    openssl rand -hex 24 >"$PASSWORD_FILE"
    # -U hashes the file in place, so the password is not visible in `ps`.
    echo "mirror:$(cat "$PASSWORD_FILE")" >"$HASHED_FILE"
    mosquitto_passwd -U "$HASHED_FILE"
  )
}

ensure_python() {
  if [ ! -x "$VENV_DIR/bin/python" ]; then python3 -m venv "$VENV_DIR"; fi
  if ! "$VENV_DIR/bin/python" -c "import paho" 2>/dev/null; then
    "$VENV_DIR/bin/pip" install --quiet paho-mqtt
  fi
  # Versions that exist ready made for Macs.
  if ! "$VENV_DIR/bin/python" -W ignore -c "import cv2, face_recognition, mediapipe" 2>/dev/null; then
    echo "installing libraries for the camera, it takes a few minutes…"
    "$VENV_DIR/bin/pip" install --quiet "setuptools<81" "opencv-contrib-python==4.10.0.84"
    "$VENV_DIR/bin/pip" install --quiet face-recognition "mediapipe==0.10.35"
  fi
}

export_environment() {
  export MQTT_BROKER=127.0.0.1 MQTT_PORT=1884 MQTT_USERNAME=mirror
  MQTT_PASSWORD="$(cat "$PASSWORD_FILE")"
  export MQTT_PASSWORD
  export PYTHONPATH="$PWD/backend" PYTHONUNBUFFERED=1
  # The old gateway has port 8000.
  export GATEWAY_PORT=8100
  # Devices a Mac does not have are pretended by the features.
  export MIRROR_FAKE_HARDWARE="${MIRROR_FAKE_HARDWARE:-1}"
  # On the real mirror pm2 restarts it, here run_mirror does.
  export PM2_BIN="$PWD/dev/pm2.sh"
  export PATH="$VENV_DIR/bin:$PATH"
}

# Starts the mirror again whenever it ends, like pm2.
run_mirror() {
  local node=""
  trap 'rm -f "$MIRROR_PID_FILE"; kill "$node" 2>/dev/null; wait "$node"; exit 0' INT TERM
  while true; do
    (cd MagicMirror && exec node ./serveronly) &
    node=$!
    echo "$node" >"$MIRROR_PID_FILE"
    wait "$node" || true
    sleep 1
  done
}

PIDS=()
stop_all() {
  trap - EXIT INT TERM
  echo
  echo "stopping…"
  # Features first, so that they can still say they are offline.
  local i
  for ((i = ${#PIDS[@]} - 1; i >= 0; i--)); do
    kill "${PIDS[$i]}" 2>/dev/null || true
    wait "${PIDS[$i]}" 2>/dev/null || true
  done
}

start_all() {
  if lsof -ti tcp:1884 -sTCP:LISTEN >/dev/null 2>&1; then
    echo "port 1884 is already in use, is dev/v1.sh running elsewhere?" >&2
    exit 1
  fi
  mkdir -p "$LOG_DIR"
  trap stop_all EXIT INT TERM
  mosquitto -c dev/mosquitto.v1.conf >"$LOG_DIR/mosquitto.log" 2>&1 &
  PIDS+=("$!")
  sleep 0.5
  if ! kill -0 "${PIDS[0]}" 2>/dev/null; then
    echo "the broker did not start:" >&2
    cat "$LOG_DIR/mosquitto.log" >&2
    exit 1
  fi
  echo "broker      127.0.0.1:1884, user mirror, password in $PASSWORD_FILE"
  local feature
  for feature in ${FEATURES[@]+"${FEATURES[@]}"}; do
    python -m "features.$feature.daemon" >"$LOG_DIR/$feature.log" 2>&1 &
    PIDS+=("$!")
    echo "feature     $feature"
  done
  if [ ! -d dev/frontend/node_modules ]; then
    (cd dev/frontend && npm install --no-audit --no-fund)
  fi
  (cd dev/frontend && exec ./node_modules/.bin/vite) >"$LOG_DIR/dev-app.log" 2>&1 &
  PIDS+=("$!")
  # Without Electron, the page of the mirror is opened in a browser.
  if [ ! -d MagicMirror/node_modules ]; then
    (cd MagicMirror && npm run install-mm)
  fi
  run_mirror >"$LOG_DIR/core.log" 2>&1 &
  PIDS+=("$!")
  echo "mirror      http://localhost:8080"
  echo "dev app     http://localhost:5174"
  echo "gateway     http://127.0.0.1:$GATEWAY_PORT"
  echo "logs        $LOG_DIR"
  echo "messages    dev/v1.sh watch"
  echo "Ctrl+C stops everything"
  wait
}

ensure_password
export_environment
case "${1:-start}" in
  start)
    ensure_python
    start_all
    ;;
  watch)
    exec mosquitto_sub -h "$MQTT_BROKER" -p "$MQTT_PORT" -u "$MQTT_USERNAME" \
      -P "$MQTT_PASSWORD" -t 'smartmirror/#' -v
    ;;
  pub)
    exec mosquitto_pub -h "$MQTT_BROKER" -p "$MQTT_PORT" -u "$MQTT_USERNAME" \
      -P "$MQTT_PASSWORD" -q 1 -t "$2" -m "$3"
    ;;
  run)
    ensure_python
    shift
    exec "$@"
    ;;
  *)
    sed -n '2,/^set /p' "$0" | sed '$d;s/^# \{0,1\}//'
    exit 1
    ;;
esac
