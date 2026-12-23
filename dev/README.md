# dev/

Local development tooling — everything here is for running the project on
your own machine, not on the Pi. Nothing in this folder is deployed
(`deploy.sh`/`setup.sh` never touch it).

## `run.sh`

Starts backend + MagicMirror + frontend locally, no Pi needed:

```bash
dev/run.sh            # start everything
dev/run.sh --clean    # wipe dev/var/ first (fresh mkcert cert, venv, logs)
```

Ctrl+C stops everything it started.

**Mirror state is shared with the Pi, not isolated.** `run.sh` reads/writes
`backend/data/smartmirror.db` and `backend/var/` directly — the same files a
Pi uses — not a separate dev copy. Enrolling your own face from this
machine's webcam, or building a scene while testing, is real mirror state:
it will show up in `git status`/`git diff` on `backend/data/smartmirror.db`
like any other change. Review before committing. `--clean` does **not**
touch this state (it only wipes `dev/var/`'s TLS cert/venv/logs) — there is
no dev-only `--clean` for the DB/dataset by design, since wiping them would
delete real enrolled profiles too.

Missing dependencies are installed automatically on first run — the Python
venv for the backend (including the camera feature's face_recognition/
mediapipe/opencv stack, which can take a minute the first time), and
`npm install` for MagicMirror (prod deps only, no Playwright), `frontend/`
and `dev/frontend/`, whichever haven't been set up yet. It does not open any
browser tabs for you — open the URLs it prints (frontend, MagicMirror,
hardware simulator) yourself.

It also prints this machine's LAN IP (best-effort — `route`/`ifconfig` on
macOS, `ip route` on Linux) and starts the frontend/hardware-simulator Vite
servers pinned to it, so another device on the same network (a phone, say)
can open `https://<lan-ip>:5173` and actually reach the backend/broker —
not just this machine's own browser.

**TLS via mkcert:** if `mkcert` is installed (`brew install mkcert`),
`run.sh` generates a cert for `localhost`/`127.0.0.1`/the LAN IP into
`dev/var/tls/` and runs the frontend, hardware simulator and mosquitto's
WebSocket listener over `https://`/`wss://` with it. Unlike the Pi's
self-signed cert (`setup.sh`), mkcert's cert is signed by a **local CA it
installs into this Mac's trust store**, so this machine gets zero browser
warnings automatically. A phone on the LAN needs that CA too — `run.sh`
copies it to `dev/var/tls/rootCA.pem`; transfer it to the phone (AirDrop,
etc.) and install it as a trusted certificate once. After that, the phone
also gets a secure context with no warning, so camera/enrollment works from
it too — not just `http://localhost` on this machine, which was the only
option before. Without `mkcert`, `run.sh` falls back to the old plain
`http://`/`ws://` setup (camera/enrollment then only works at
`http://localhost:5173` on this machine).

The cert is reissued automatically whenever this machine's LAN IP changes
(different Wi-Fi, a new network) — the trusted CA itself never changes, so
nothing needs reinstalling on the phone when that happens, only the leaf
cert's IP.

**What it starts:**

- a local mosquitto broker — `dev/var/mosquitto.tls.conf` (generated,
  WebSocket 9001 over `wss://` with the mkcert cert) when mkcert is
  available, else `mosquitto.dev.conf` (plain TCP 1883 + plain WebSocket
  9001, no TLS)
- the hardware-free backend features: `scenes`, `modules`, `ai_modules`,
  `mic`, `presence`, plus the `gateway` (:8000)
- the **real** camera feature (`features.camera.daemon`, :8001) — see below
- MagicMirror in server-only mode (`npm run server`, :8080 — no Electron
  window, since that needs a real display/wayland/x11 session)
- the frontend Vite dev server (:5173), pointed at the local gateway/broker
- the hardware simulator (`dev/frontend/`, :5174) — see below

**What it deliberately does NOT start as real daemons:** `radar`,
`distance`, `display` — these own real hardware (UART radar, GPIO
ultrasonic sensor, DDC/CI monitor) that a dev machine doesn't have. Each has
its own simulator in the hardware simulator app (below) that runs the real
daemon's decision logic in the browser instead. **`presence`** IS a real
daemon here (step 2, above) — it has no hardware of its own, just combines
radar's and distance's own presence verdicts (published by their
simulators) into the real `smartmirror/global/presence` everything else
subscribes to (see `backend/features/presence/combiner.py` — present only
once **both** sensors currently agree, fail-safe to absent otherwise).

## Camera — the real daemon, on your webcam

Unlike radar/distance/display, the camera feature runs **for real** —
`MIRROR_CAMERA_SOURCE=webcam` swaps `backend/features/camera/webcam_source.py`
in for Picamera2 (see its docstring and `supervisor.py`'s `_ensure_camera()`),
so the actual `face_recognition`/mediapipe pipeline processes real frames
from whatever webcam is on the machine running `dev/run.sh` (laptop built-in
or USB). Everything past frame capture — face recognition, the idle/face/
gesture/learn mode machine, the MJPEG stream, mode-switch RPCs — is the
exact same code path as on a Pi.

**Known gap:** gesture detection (finger counting) silently disables itself
if the installed mediapipe build has no legacy `mp.solutions` API — true for
every macOS-arm64 PyPI wheel found so far (mediapipe 1.x dropped it; 0.10.x's
arm64 wheel never shipped it either). The capture loop logs one warning and
keeps streaming with no gesture overlay; face recognition, the MJPEG stream,
and idle/face/learn modes are unaffected. A Pi install (Linux wheel) isn't
affected — `requirements.txt` is unchanged.

**macOS camera permission:** the first time a process opens the webcam,
macOS will ask the current terminal/app for Camera access (System Settings →
Privacy & Security → Camera) — approve it once, then re-run `dev/run.sh`.

**Enrollment:** training a face (the dev console's "Learn" flow) writes into
`backend/var/dataset/` and `backend/var/encoded_faces.pickle` — the SAME
files a Pi uses (see the shared-state note above). There is no dev-only
dataset any more: a photo enrolled from this machine's webcam becomes a real
profile, with a real `camera_photos` row in the committed DB.

## `frontend/` — hardware simulator

A standalone one-page React app (same visual language as the real
`frontend/`, but its own tiny project — no shared build, no Redux) at
`http://localhost:5174`. One box per simulated device, each running that
device's real decision pipeline in the browser (ported from the Python
daemon it stands in for) rather than just flipping a status flag:

- **Radar** — a click-and-drag map (same scale as the real dev console's)
  places a person in front of the simulated LD2450; the box runs the actual
  axis-correction/smoothing/zone/entry-debounce pipeline
  (`radarSim.ts`/`useRadarSimulator.ts`) and serves the real CONTROL/RPC
  topics, so calibration changes from elsewhere on the bus behave exactly
  like they would against the real daemon.
- **Distance** — same idea for the HC-SR04 (`distanceSim.ts`/
  `useDistanceSimulator.ts`): a 1D click/drag on an analogous map sets a
  simulated distance, run through clean/average/presence-tracker logic.
  Deliberately does **not** publish `smartmirror/distance/reading`
  continuously — only this sensor's own `smartmirror/distance/presence` on
  an actual present/absent transition (the `presence` feature, started by
  this same script, combines it with radar's into the real
  `smartmirror/global/presence` — see `backend/features/presence/
  combiner.py`), matching what the real traffic on the bus should look like
  (see `backend/features/distance/mqtt.py`'s `publish_config()`, which now
  pushes retained `CONFIG` on startup for this box to read).
- **Display** — a colored "screen" panel driven by brightness/RGB gain
  sliders (`displaySim.ts`/`useDisplaySimulator.ts`), going black when
  power is standby. Handles the real `smartmirror/display/control/*`
  commands (power/brightness/contrast/rgb/off_delay/get_state) and
  publishes the same retained `smartmirror/display/state` shape the real
  daemon does — including that `power` is the raw DDC/CI int (1 = on,
  4 = standby), not a plain "on"/"standby" string. Also reacts to
  `smartmirror/global/presence` the same delayed way the real daemon does:
  "present" wakes it immediately, "absent" only *schedules* standby after
  `off_delay_s`, cancellable by a "present" before it fires.

Each box subscribes to its own device's real MQTT topics, so it stays in
sync if something else on the bus changes that device's state. Below the
boxes: a live scrolling log of every message seen on `smartmirror/#`,
timestamped, horizontally scrollable for long payloads.

First-time setup: `cd dev/frontend && npm install` (then `dev/run.sh` picks
it up automatically, or run `npm run dev` directly).

**State:** the SQLite DB and dataset are the Pi's own — `backend/data/
smartmirror.db` and `backend/var/` (see the shared-state note above), not a
dev-only copy. Only the Python venv is dev-only: `dev/.venv/` —
`paho-mqtt` plus, for the camera feature, `face-recognition`,
`mediapipe==0.10.35`, `opencv-contrib-python==4.10.0.84` and
`setuptools<81` (pinned to versions with a macOS-arm64 wheel; newer
releases of opencv-contrib-python/mediapipe only ship a source tarball for
this platform, and `face_recognition_models` still imports the now
split-out `pkg_resources`). Gitignored, and has no Pi equivalent (the Pi
installs these system-wide via `backend/features/camera/setup.sh`).

Radar/distance/display state (calibration, or the display's current
brightness/contrast/RGB/power) persists to `localStorage` as well as being
served live over MQTT — the real daemons keep it in SQLite or on the
monitor itself, neither of which a browser can touch directly, so this is
the closest a page reload gets to "remembering" state without one.

## Workflow panel

Above the broker log sits a read-only flow diagram for the wake-up +
face-recognition sequence (`WorkflowPanel.tsx`/`useWakeWorkflow.ts`) — a
box per step, lighting up as the real MQTT traffic actually produces that
step, in order:

```
Radar present  AND  Distance present
            |
            v
   Presence (combined) -- smartmirror/global/presence
            |
            v
  +----------+----------+----------+
  |          |                     |
Display    Core: scanning      Camera: face mode
 wakes      (inferred*)         (mode = "face")
                                     |
                      +--------------+--------------+
                      |                             |
                 Recognized                   No match in 5s
            camera/recognition             -> Camera: mode "gesture"
```

Every box reflects something that actually happened on the bus — there is
no simulation here, just a projection of real traffic. `*` **Core: scanning**
is the one inferred step: MagicMirror's `profile.js` only emits its state
over socket.io, not MQTT, so this page can't see it directly — it lights up
between `global/presence=present` and the first recognition result/mode
change, which is when the core is actually in that state. Everything else
is a direct read of a real topic (`smartmirror/{radar,distance}/presence`,
`smartmirror/global/presence`, `smartmirror/display/state`,
`smartmirror/camera/{state,recognition}`).

Drive it either from the hardware simulator's own Radar/Distance boxes
above, or from the real app's Komunikace screen's "Motion detected" preset
(which now publishes to *both* sensors' topics, matching the AND
requirement).

Logs land in `dev/logs/<service>.log`.
