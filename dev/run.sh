#!/bin/bash
# dev/run.sh — one-shot local dev runner: backend + MagicMirror (server-only)
# + frontend, all on this machine, no Pi needed.
#
# What it starts:
#   - a local mosquitto broker (dev/mosquitto.dev.conf: plain TCP 1883 +
#     plain WebSocket 9001, no TLS — see that file for why)
#   - the backend features that have no hardware dependency: scenes, modules,
#     ai_modules, mic, presence (gateway on :8000 routes to all of them)
#   - the camera feature's real daemon (features.camera.daemon), pointed at
#     this machine's own webcam (MIRROR_CAMERA_SOURCE=webcam — see
#     backend/features/camera/webcam_source.py) instead of a Pi camera —
#     the real face_recognition/mediapipe pipeline runs unmodified on
#     whatever picture the webcam feeds it. Gesture detection (finger
#     counting) silently disables itself if the installed mediapipe build
#     has no legacy `.solutions` API (true for every macOS-arm64 PyPI wheel
#     tried so far) — everything else (face recognition, MJPEG stream,
#     idle/face/learn modes) runs for real regardless.
#   - radar/distance/display themselves are NOT started as real daemons —
#     they need hardware (UART radar, GPIO ultrasonic sensor, DDC/CI
#     monitor) a Mac doesn't have; see CLAUDE.md "Target hardware"
#   - MagicMirror in server-only mode (`npm run server`, no Electron window
#     — that needs a real display/wayland/x11 session)
#   - the frontend Vite dev server, pointed at the local backend/broker
#     instead of the Pi
#   - the hardware simulator (dev/frontend/, :5174) — a one-page app that
#     stands in for camera/radar/distance/display, publishing the same
#     retained MQTT state those daemons would
#
# Missing deps are installed automatically on first run: a dedicated Python
# venv for the backend (dev/.venv/), and `npm install` for MagicMirror,
# frontend/ and dev/frontend/ if their node_modules/ is missing.
#
# Mirror state (SQLite DB, face dataset, encoded_faces.pickle, etc.) is read
# and written directly at the SAME paths a Pi uses — backend/data/
# smartmirror.db and backend/var/ — not a separate dev/ copy. That is a
# deliberate choice: enrolling a face from this machine's webcam, building a
# scene, etc. all land in the one real DB (which is committed to git), the
# same as they would from the Pi. There is no isolation — a profile you
# enroll here from your own face, or any scene you build while testing, IS
# real mirror state and will show up in `git status`/`git diff` on
# backend/data/smartmirror.db like any other change; review before
# committing. Only things with no Pi equivalent (TLS cert, mosquitto conf,
# logs, this script's own Python venv) stay under dev/var/.
#
# Usage: dev/run.sh [--clean]
#   --clean   wipe dev/var/ first (fresh mkcert cert/venv/logs — does NOT
#             touch backend/data/ or backend/var/, which this script shares
#             with the Pi and never wipes)
set -u

# Best-effort LAN IP (macOS via `route`, Linux via `ip route`) — used so
# another device on the same network (e.g. a phone) can reach this machine's
# backend/broker, not just the browser tab that started them.
lan_ip() {
  local iface
  if command -v route >/dev/null 2>&1; then
    iface="$(route get 1.1.1.1 2>/dev/null | awk '/interface:/{print $2}')"
    [ -n "$iface" ] && ifconfig "$iface" 2>/dev/null | awk '/inet /{print $2; exit}'
  elif command -v ip >/dev/null 2>&1; then
    ip route get 1.1.1.1 2>/dev/null | awk '/src/{for(i=1;i<=NF;i++) if ($i=="src") print $(i+1)}'
  fi
}
LAN_IP="$(lan_ip)"

DEV_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$DEV_DIR/.." && pwd)"
BACKEND_DIR="$REPO_ROOT/backend"
FRONTEND_DIR="$REPO_ROOT/frontend"
MM_DIR="$REPO_ROOT/MagicMirror"
VAR_DIR="$DEV_DIR/var"
LOG_DIR="$DEV_DIR/logs"

if [ "${1:-}" = "--clean" ]; then
  echo "▸ wiping $VAR_DIR"
  rm -rf "$VAR_DIR"
fi
mkdir -p "$VAR_DIR" "$LOG_DIR"

# TLS via mkcert — unlike the Pi's openssl self-signed cert (setup.sh), a
# mkcert-issued cert is signed by a LOCAL CA that mkcert installs into this
# Mac's system/browser trust store, so this machine gets zero warnings for
# free. A phone on the same LAN still needs that CA installed once (mkcert
# prints its path below; AirDrop/transfer dev/var/tls/rootCA.pem to the
# phone and install it as a trusted profile) — after that, https://<lan-ip>
# and wss://<lan-ip>:9001 both just work, with no "accept risk" click ever,
# unlike a plain self-signed cert the phone would have to click through.
# Falls back to the plain ws://+http:// dev setup (mosquitto.dev.conf,
# VITE_MIRROR_TLS_DIR unset) if mkcert isn't installed.
TLS_DIR="$VAR_DIR/tls"
MOSQUITTO_CONF="$DEV_DIR/mosquitto.dev.conf"
if command -v mkcert >/dev/null 2>&1; then
  # Regenerate whenever the LAN IP baked into the cert's SAN list doesn't
  # match this run's — a laptop moving between networks (home, office,
  # a phone's hotspot, ...) gets a fresh IP each time, and a cert issued
  # for the old one fails hostname validation on the new one even though
  # the CA itself (already trusted on this Mac/phone) hasn't changed. The
  # CA/rootCA.pem stays exactly as installed — only the leaf cert rotates.
  NEEDS_CERT=0
  if [ ! -f "$TLS_DIR/cert.pem" ] || [ ! -f "$TLS_DIR/key.pem" ]; then
    NEEDS_CERT=1
  elif [ -n "$LAN_IP" ] && ! openssl x509 -in "$TLS_DIR/cert.pem" -noout -ext subjectAltName 2>/dev/null | grep -q "$LAN_IP"; then
    echo "▸ LAN IP changed (now $LAN_IP) — reissuing cert for it"
    NEEDS_CERT=1
  fi
  if [ "$NEEDS_CERT" = 1 ]; then
    echo "▸ generating mkcert TLS cert ($TLS_DIR)…"
    mkdir -p "$TLS_DIR"
    # -install needs an interactive sudo prompt (Keychain write) the first
    # time ever on this machine — run.sh must itself run in an interactive
    # terminal for that prompt to reach you. Re-run (idempotent) each time
    # rather than gating on rootCA.pem existing, since mkcert writes that
    # file even when the system-trust step fails (e.g. no terminal for
    # sudo) — a stale rootCA.pem would otherwise mask a CA that was never
    # actually trusted, silently leaving this machine's own browser warning.
    mkcert -install \
      || echo "  ! mkcert -install failed (needs an interactive sudo prompt) — re-run dev/run.sh in a normal terminal, or run 'mkcert -install' by hand, else even this machine will see the browser warning"
    ( cd "$TLS_DIR" && mkcert -cert-file cert.pem -key-file key.pem \
        localhost 127.0.0.1 ::1 ${LAN_IP:+"$LAN_IP"} )
    cp "$(mkcert -CAROOT)/rootCA.pem" "$TLS_DIR/rootCA.pem" 2>/dev/null || true
  fi
  if [ -f "$TLS_DIR/cert.pem" ] && [ -f "$TLS_DIR/key.pem" ]; then
    export VITE_MIRROR_TLS_DIR="$TLS_DIR"
    MOSQUITTO_CONF="$VAR_DIR/mosquitto.tls.conf"
    cat >"$MOSQUITTO_CONF" <<MOSQ
listener 1883
protocol mqtt

listener 9001
protocol websockets
cafile $TLS_DIR/cert.pem
certfile $TLS_DIR/cert.pem
keyfile $TLS_DIR/key.pem

allow_anonymous true
MOSQ
    echo "  • https:// + wss:// (mkcert cert — trusted on this machine automatically)"
    echo "  • phone on the LAN: install $TLS_DIR/rootCA.pem once to trust it too"
  fi
else
  echo "! mkcert not found (brew install mkcert) — staying on plain http/ws (camera needs http://localhost on this machine only)"
fi

# Dedicated venv — Homebrew's python3 is externally-managed (no plain `pip
# install`), and we don't want to touch the system interpreter just for one
# dev-only dependency. Only paho-mqtt is needed: the hardware-free features
# (scenes/modules/ai_modules/mic) otherwise import stdlib + in-repo code
# only (camera/radar/distance/display — which do pull in picamera2/serial/
# RPi.GPIO — are deliberately not started by this script at all).
VENV_DIR="$DEV_DIR/.venv"
if [ ! -x "$VENV_DIR/bin/python3" ]; then
  echo "▸ creating $VENV_DIR"
  python3 -m venv "$VENV_DIR"
fi
PY="$VENV_DIR/bin/python3"
PIP="$VENV_DIR/bin/pip"
if ! "$PY" -c "import paho" >/dev/null 2>&1; then
  echo "▸ installing paho-mqtt into dev/.venv"
  "$PIP" install --quiet paho-mqtt
fi

# camera feature deps — only needed for the real face_recognition/mediapipe
# pipeline against the webcam (see above). Pinned to versions confirmed to
# have a macOS-arm64 wheel (no source build): opencv-contrib-python and
# mediapipe's newest releases only ship a .tar.gz for this platform/Python
# combination, and face_recognition_models (pulled in by face-recognition)
# still imports the now-split-out `pkg_resources`, hence setuptools<81.
if ! "$PY" -c "import face_recognition, mediapipe, cv2" >/dev/null 2>&1; then
  echo "▸ installing camera deps into dev/.venv (face_recognition, mediapipe, opencv — may take a minute)"
  "$PIP" install --quiet "setuptools<81" "opencv-contrib-python==4.10.0.84"
  "$PIP" install --quiet face-recognition "mediapipe==0.10.35"
fi

export PYTHONPATH="$BACKEND_DIR"
export MQTT_BROKER=127.0.0.1
export MQTT_PORT=1883
export MAGICMIRROR_DIR="$MM_DIR"
export MIRROR_CAMERA_SOURCE=webcam
# Index among AVFoundation's enumerated capture devices — 0 is the built-in
# FaceTime camera. An iPhone via Continuity Camera can show up at a higher
# index (seen at 1 on this machine), but only while actively connected
# (unlocked, nearby, same Apple ID/Wi-Fi) — it drops out of
# `system_profiler SPCameraDataType` otherwise, so a fixed index isn't
# reliable for it. Override with MIRROR_WEBCAM_INDEX once it's confirmed
# connected.
export MIRROR_WEBCAM_INDEX="${MIRROR_WEBCAM_INDEX:-1}"

# npm install for anything that hasn't been set up yet. MagicMirror uses
# install-mm (prod deps only) rather than install-mm:dev — that variant also
# pulls Playwright/Chromium, which server-only mode never needs.
npm_install_if_missing() {  # npm_install_if_missing <dir> <npm-script-or-"install">
  local dir="$1" script="$2"
  if [ -d "$dir/node_modules" ]; then return; fi
  echo "▸ installing deps: $dir"
  if [ "$script" = "install" ]; then
    ( cd "$dir" && npm install --no-audit --no-fund )
  else
    ( cd "$dir" && npm run "$script" )
  fi
}
npm_install_if_missing "$MM_DIR" "install-mm"
npm_install_if_missing "$FRONTEND_DIR" "install"
npm_install_if_missing "$DEV_DIR/frontend" "install"

PIDS=()

# Kill a PID and every descendant it has (e.g. `npm run dev`'s node process
# AND the vite child it spawns) — walked via `pgrep -P`, since macOS has no
# `setsid`/reliable process-group trick available to a plain background job
# started the ordinary way (`cmd &`), and a plain `kill PID` on the
# run_bg() wrapper only ever reached ITS subshell, never what it ran —
# leaving the actual worker (notably the camera daemon, still holding the
# webcam open) orphaned and running after Ctrl+C.
kill_tree() {  # kill_tree <signal> <pid>
  local sig="$1" pid="$2"
  local child
  for child in $(pgrep -P "$pid" 2>/dev/null); do
    kill_tree "$sig" "$child"
  done
  kill "-$sig" "$pid" 2>/dev/null
}

cleanup() {
  echo
  echo "▸ stopping…"
  for pid in "${PIDS[@]:-}"; do
    kill_tree TERM "$pid"
  done
  # Give everything a moment to exit cleanly (camera releases the webcam,
  # mosquitto flushes, etc.) before escalating — a stuck process must not
  # leave this script hanging forever.
  for _ in 1 2 3 4 5; do
    sleep 0.3
    still=0
    for pid in "${PIDS[@]:-}"; do
      kill -0 "$pid" 2>/dev/null && still=1
    done
    [ "$still" = 0 ] && break
  done
  for pid in "${PIDS[@]:-}"; do
    kill_tree KILL "$pid"
  done
  echo "✓ stopped"
}
trap cleanup EXIT INT TERM

run_bg() {  # run_bg <name> <logfile> <cmd...>
  local name="$1" log="$2"; shift 2
  echo "▸ starting $name"
  ( "$@" ) >"$LOG_DIR/$log" 2>&1 &
  PIDS+=("$!")
}

echo "════════════════════════════════════════════"
echo "  Smart Mirror — local dev (backend + MagicMirror + frontend)"
echo "════════════════════════════════════════════"
echo "  logs: $LOG_DIR"
echo

# 1. MQTT broker ------------------------------------------------------------
# Always start a fresh broker rather than reusing one that's already up —
# a reused broker keeps whatever it last had retained (notably
# smartmirror/global/presence), so the camera daemon would see a stale
# "present" and jump straight to face mode instead of starting in idle.
if command -v mosquitto >/dev/null; then
  EXISTING_MOSQUITTO_PID="$(lsof -ti tcp:1883 -sTCP:LISTEN 2>/dev/null || true)"
  if [ -n "$EXISTING_MOSQUITTO_PID" ]; then
    echo "▸ stopping mosquitto already running on :1883 (pid $EXISTING_MOSQUITTO_PID) to clear stale retained state"
    kill $EXISTING_MOSQUITTO_PID 2>/dev/null || true
    sleep 1
  fi
  run_bg "mosquitto" "mosquitto.log" mosquitto -c "$MOSQUITTO_CONF"
  sleep 1
else
  echo "✗ mosquitto not found — install it: brew install mosquitto"
  exit 1
fi

# 2. Backend: DB init + hardware-free features -------------------------------
( cd "$BACKEND_DIR" && "$PY" -c \
  'from shared import db, paths; paths.ensure_var_dirs(); db.init(); print("▸ applying DB migrations:", paths.DB_PATH)' )

run_bg "scenes"     "scenes.log"     "$PY" -m features.scenes.service
run_bg "modules"    "modules.log"    "$PY" -m features.modules.daemon
run_bg "ai_modules" "ai_modules.log" "$PY" -m features.ai_modules.daemon
run_bg "mic"        "mic.log"        "$PY" -m features.mic.daemon
run_bg "camera"     "camera.log"     "$PY" -m features.camera.daemon
# presence combines radar + distance into smartmirror/global/presence (see
# backend/features/presence/combiner.py) — real, hardware-free, so it runs
# here unlike radar/distance themselves. The hw simulator (step 5) publishes
# the two sensors' own presence topics this listens on.
run_bg "presence"   "presence.log"   "$PY" -m features.presence.daemon
sleep 1
run_bg "gateway"    "gateway.log"    "$PY" -m gateway

# 3. MagicMirror (server-only — no Electron window needed) ------------------
run_bg "magicmirror" "magicmirror.log" bash -c "cd '$MM_DIR' && npm run server"

# 4. Frontend -----------------------------------------------------------------
# VITE_MQTT_URL pinned explicitly (not left to the browser-host fallback in
# resolveMqttUrl()) so every piece — backend, MagicMirror core, both
# frontends — ends up on the exact same broker this script just started,
# regardless of whether the page is opened as localhost, 127.0.0.1 or the
# LAN IP below. Pinned to the LAN IP (not 127.0.0.1) when one was found, so
# another device on the network (e.g. a phone) can actually reach the
# backend/broker — a loopback address baked into the bundle would otherwise
# have that device try to reach itself.
#
# With the mkcert TLS cert above, the page is a secure context (https://) on
# ANY host, including the LAN IP — so camera/enrollment works from a phone
# too, not just http://localhost on this machine (the old plain-http
# limitation). WS_SCHEME/HTTP_SCHEME flip to wss/https together with it.
DEV_HOST="${LAN_IP:-127.0.0.1}"
HTTP_SCHEME="http"; WS_SCHEME="ws"
[ -n "${VITE_MIRROR_TLS_DIR:-}" ] && HTTP_SCHEME="https" && WS_SCHEME="wss"
run_bg "frontend" "frontend.log" bash -c \
  "cd '$FRONTEND_DIR' && VITE_MIRROR_HTTP=http://$DEV_HOST:8000 VITE_MQTT_URL=$WS_SCHEME://$DEV_HOST:9001 npm run dev"

# 5. Hardware simulator (dev/frontend) ---------------------------------------
# Stands in for radar/distance/display — publishes the same retained
# STATUS/STATE topics those daemons would, so the rest of the stack can't
# tell the difference. Camera is NOT simulated here any more — it's the
# real daemon from step 2, running against this machine's webcam. See
# dev/frontend/README.md.
HW_SIM_DIR="$DEV_DIR/frontend"
run_bg "hw-sim" "hw-sim.log" bash -c \
  "cd '$HW_SIM_DIR' && VITE_MQTT_URL=$WS_SCHEME://$DEV_HOST:9001 npm run dev"

FRONTEND_URL="$HTTP_SCHEME://localhost:5173"
HW_SIM_URL="$HTTP_SCHEME://localhost:5174"
MM_URL="http://127.0.0.1:8080"

echo
echo "────────────────────────────────────────────"
echo "  frontend     $FRONTEND_URL"
echo "  hw simulator $HW_SIM_URL"
echo "  gateway      http://127.0.0.1:8000"
echo "  magicmirror  $MM_URL"
echo "  mqtt $WS_SCHEME      $WS_SCHEME://127.0.0.1:9001"
if [ -n "$LAN_IP" ]; then
  echo "────────────────────────────────────────────"
  echo "  On the local network (another device, e.g. a phone):"
  echo "  frontend     $HTTP_SCHEME://$LAN_IP:5173"
  echo "  hw simulator $HTTP_SCHEME://$LAN_IP:5174"
  if [ "$HTTP_SCHEME" = "https" ]; then
    echo "  (secure context on this IP too — camera/enrollment works from the"
    echo "   phone, but only once it trusts $TLS_DIR/rootCA.pem — install it"
    echo "   there first, see the mkcert note above)"
  else
    echo "  (camera/enrollment needs a secure context — only works at"
    echo "   http://localhost:5173 on this machine, not over this IP)"
  fi
fi
echo "────────────────────────────────────────────"
echo "  camera is the real daemon on this machine's webcam (:8001)"
echo "  radar / distance / display are NOT started as real daemons —"
echo "  toggle them from the hw simulator instead"
echo "  Ctrl+C to stop everything"
echo

wait
