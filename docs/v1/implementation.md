# SmartMirror implementation guide v1

This is the work order for the agent who builds the new communication between the parts of the mirror. It belongs together with `plan.md`, `database.md` and `workflows.html` in `docs/v1/`. Start with `plan.md`.

## What you are building

Every part of the mirror talks through one MQTT broker with one set of topic rules, only one feature opens the database, and the app talks only to the gateway. The workflows in `workflows.html` are the contract. The code does not work this way yet.

| | Today | Target |
|---|---|---|
| App | Connects to Mosquitto itself over WebSocket on port 9001, plus some HTTP | Talks only to the gateway over HTTPS |
| Database | Opened by most features and shared through `backend/data/` | Opened only by the new feature `data` |
| Settings | Every feature reads its own from the database | `data` sends them on `{feature}/config/set` |
| Requests | `…/rpc/…` topics with `_rid`, `_reply` and `ok` | `command/{name}` and `result/{name}` with `requestId` and `status` |
| People | Identified by name | Identified by `profileId` |
| Photos | Files plus the table `camera_photos` | Only files, owned by `camera` |
| Topic shapes | Different in every feature | `smartmirror/{feature}/{kind}` or `smartmirror/{feature}/{kind}/{name}` |

### Read first

1. `docs/v1/database.md`: the schema, the rules and the functions of `data`. It must contain the table `messages`. If it does not, you have an old version, stop and ask for the new one.
2. `docs/v1/workflows.html`: the workflows and the list of all topics.
3. `CLAUDE.md` and `backend/README.md` for the conventions of the repository. Where they describe the old communication, this document wins.

### How to read the workflows

- A step with an arrow is a message. The topic and its data are exact, including the names of the keys.
- A step without an arrow is work inside one feature.
- The data are examples. Numbers and texts differ in reality, the keys and types do not.
- Settings in the workflow **Data sends out the settings** are complete. `display` also has optional keys that are sent only when somebody set them, see `database.md`.
- Step order matters inside one workflow, with one exception: in **Switching the mirror on** the features start in any order.
- The same content is in `workflows.html` as JSON, in the element `<script id="workflow-data">`, one step per line. Read that instead of the page itself, and use it for tests instead of copying payloads by hand.

### Out of scope

- The app in `frontend/`. It is a separate task, but it must be finished before the new version goes to the mirror, see [Order of work](#order-of-work).
- New behaviour that is in no workflow.
- What the speaker plays. Build only the topics listed for `speaker`.
- Topics that start with `mirror/`. They belong to Home Assistant, see [Broker](#broker).

## Rules for every message

1. **Payload** is always one JSON object in UTF-8. Never a bare string or number. Keys are `camelCase`.
2. **Retained** are `online`, `config` and `state`, always. Never `command`, `result`, `event` and `stream`.
3. **Every start and every reconnect** sends `online` and all current `state` topics again, because the broker does not keep them over its own restart. `data` sends all `config` too.
4. **Last will** is `{"online":false}` on `{feature}/online`, retained. On a normal stop the feature sends the same message itself before it disconnects, because the broker does not send the last will then.
5. **Subscribe first, then send `online` true.** Whoever sees `online` can send a command at once.
6. **`requestId`** is a new random text for every request. The answer copies it. Whoever gets a `result` with an unknown `requestId` ignores it.
7. **A command with `requestId` always gets exactly one result**, also when it fails: `{"requestId":"a1","status":"error","error":"notFound"}`. A command without `requestId` gets none.
8. **`error` is a code**, not a sentence. The codes are in `database.md`. New ones here are `cameraOffline`, `notShown`, `offline`, `timeout` and `failed` for everything unexpected. Put the details in the log.
9. **A repeated command must do no harm.** The broker may deliver a message twice. Remember the last 200 values of `requestId` with their results. When one comes again, send the same result and do nothing else.
10. **A retained message on a `command` topic is ignored.** It can only be a mistake, and it would run again after every restart.
11. **State says what is real.** Send it after the change happened, not when it was requested.
12. **Delivery level** is QoS 1 for everything and QoS 0 for `stream`. Connect with a clean session, so nothing old is queued.

### Times

| What | Time | Who measures it |
|---|---|---|
| Looking for a face | 5 s | `camera` |
| Live data without renewal (`radar`, `distance`) | 6 s | the sensor |
| Camera in dev mode without renewal | 20 s | `camera` |
| Renewal by the gateway | every 2 s | `gateway` |
| Scene preview without a new message | 90 s | `core` |
| Waiting for `core/result/module-load` | 15 s | `scenes` |
| Waiting for a result, one feature from another | 10 s | whoever asked |
| Waiting for a result, `gateway` | 15 s, for a recording its length plus 10 s | `gateway` |
| Waiting for `ai_modules/result/install` | 5 min | `gateway` |
| Dimming after leaving | `dimTimeoutS` | `core` |
| Switching the monitor off after leaving | `offDelayS` | `display` |

The gateway waits longer than the features do among themselves. Otherwise the app would get `timeout` instead of the real reason, for example `cameraOffline`.

## Shared code

Write this first and only once. No feature may use the MQTT library directly.

### `backend/shared/topics.py`

All topic names as constants or small functions, plus the kinds and which of them are retained. No topic is written as text anywhere else in Python.

### `backend/shared/bus.py`

A new class on top of the existing `MqttClient` in `backend/shared/mqtt_client.py`. Keep what works there: reconnecting and subscribing again after a reconnect. Do not use `serve()`, it implements the old request format and is deleted at the end.

```python
bus = Bus("radar")                                # sets the last will before connecting

bus.on_config(apply_config)                       # radar/config/set
bus.on_command("calibrate", calibrate)            # returns dict or None, raises BusError
bus.on("core/state", on_core_state)               # a topic of another feature

bus.state({"active": True, "present": False})     # radar/state, retained and remembered
bus.state(payload, name="photos")                 # camera/state/photos
bus.event("gesture", {"fingers": 2})
bus.stream({"targets": []})

bus.request("data", "config-save", {...}, timeout=10)   # waits, returns the result or raises BusError
bus.start()                                       # subscribe, then online, then all remembered states
bus.stop()                                        # online false, then disconnect

raise BusError("moduleInUse", profileIds=[1])     # becomes the error result
```

What it has to take care of:

- **Threads.** The MQTT library calls handlers on its network thread. Never block it. Config, commands and other topics go to one queue per feature and are handled in the order they came. Results are matched on the network thread, so `request()` inside a handler does not wait for itself.
- **Long work** such as training, installing, recording or the agent runs in its own thread, so the feature keeps answering. The result is sent when the work ends. The same applies to a command that has to wait for another feature, for example `profile-delete` waiting for the camera.
- **A broken payload** is logged and ignored. It must never stop the feature.
- **Logs** contain the topic and the `requestId`, never the payload. Payloads carry passwords and photos.

### `MagicMirror/js/bus.js`

The same rules in JavaScript for `core`, using the `mqtt` package that `profile.js` already uses.

### Tests of the contract

Add `backend/tests/test_contract.py`. It reads the JSON from `docs/v1/workflows.html` and checks that:

- every topic in the workflows exists in `topics.py` and the other way round,
- the kinds that are retained match,
- every feature subscribes to what the JSON lists under `subscriptions`.

Add a fake broker for tests that keeps retained messages, matches `+` in subscriptions and can simulate a crash with a last will. Each variant of a workflow then becomes one test: send the messages the tested feature receives, compare the ones it sends.

## Broker

- **Large messages.** `max_packet_size 25000000`. Photos have up to 15 MB, and since version 2.1 the broker disconnects whoever sends more than 2 MB.
- **No persistence.** `persistence false`. After a restart the features send everything again.
- **Password.** `allow_anonymous false` and a password file. `scenes/config/set` carries passwords of modules, so nobody else may read it. Create the password in `backend/setup.sh`, store it outside the repository, and pass it to the features and to MagicMirror through the environment.
- **WebSocket listener 9001** is removed when the app no longer needs it.
- **Home Assistant.** The modules `MMM-AI-Display` and `MMM-Assist-Status` listen on this broker to `mirror/display/…` and `mirror/assist/…`. Home Assistant has to reach port 1883, so check how it connects before you limit the listener to `127.0.0.1`. Give it its own user that may use only `mirror/#`, and give both modules the login too.
- The configuration is written by `backend/features/camera/setup.sh` today. Move it to `backend/setup.sh`, the broker does not belong to the camera. Change `dev/mosquitto.dev.conf` the same way.

## Features

### Structure of a feature

New and rewritten features have the same files and the same split as the current ones. `backend/features/display/` is the model.

| File | Contents |
|---|---|
| `constants.py` | Fixed values such as pins, codes and limits. No logic. Topics are in `shared/topics.py`. |
| `driver.py` | Only when the feature controls a device. Talks to the hardware and nothing else. |
| other files | One job each, named after it, for example `combiner.py`, `codegen.py`, `install.py`. |
| `service.py` | The rules. Knows nothing about MQTT or HTTP, so it can be tested without a broker. |
| `mqtt.py` | Receives messages, calls `service.py` and sends the results. No rules. |
| `http.py` | Only where HTTP stays. In v1 that is the live picture of `camera`. |
| `daemon.py` | Starts the feature: logging, connecting the parts, a clean stop. No rules. |
| `{feature}.service` | Template of the systemd unit with `__USER__`, `__GROUP__`, `__BACKEND_DIR__` and `__PYTHON__`. |
| `setup.sh` | Installs the packages and the unit. Uses `shared/setup-lib.sh` and fills in the template with `sed`. |
| `tests/test_*.py` | Tests next to the code they cover. |
| `tools/` | Scripts run by hand. Not collected by pytest. |

- **Calls go one way:** `daemon.py` → `mqtt.py` → `service.py` → `driver.py` and the other files. Never back.
- **It starts** with `python3 -m features.{feature}.daemon`.
- **No `__init__.py`** in `features/`.
- **Hardware libraries** are imported inside functions, so the tests run on a Mac.
- **Every file starts with a docstring** that says what belongs in it. Comments explain why, not what. Code, comments and output of scripts are in English.
- **Choosing by one value** uses `match` in Python and `switch` in JavaScript, not a chain of `if`/`elif`/`else`. A plain `if` stays for a single check and for conditions about different things.
- **A missing file is fine** when the feature has nothing to put in it. Do not create empty ones.

`radar`, `distance`, `scenes` and `presence` do not follow this fully yet: `radar` has its topics in `mqtt.py`, `radar` and `distance` have their rules in `daemon.py`, `scenes` starts from `service.py`, and `presence` has neither `mqtt.py` nor a unit file. Bring each one to this structure in the step that rewrites it. `config.py`, which reads settings from the database, disappears everywhere.

### `data` (new)

**Where:** `backend/features/data/`. The database layer comes from `database.md`, this task adds `mqtt.py`, `daemon.py`, `setup.sh` and the unit `data.service`.

- **It remembers** who is at the mirror (`core/state`), whether the monitor is on (`display/state`), whether the camera runs (`camera/online`) and which profile it last sent settings for.
- **On start** it subscribes and waits up to one second for the retained `core/state` and `modules/state`, then sends all settings. Without `core/state` it uses the default profile. Without `modules/state` it does not touch the catalog.
- **`display/config/set` and `core/config/set`** follow the profile at the mirror. When `core/state` changes `profileId`, send both again. When only `mode` changes, send nothing. For `profileId` null use the default profile.
- **`scenes/config/set`** always contains the scenes and modules of all profiles, but only modules that are installed.
- **After a save** send the result first, then the new `config/set`, then `event/changed`. `module-uninstall` is the exception: send the new `scenes/config/set` before the result, so the mirror stops using the module before its folder is deleted. For `profile-delete` send the new `state/profiles` before the result, as in the workflow.
- **Messages for people** follow the rules under *Showing a message* in `database.md`. Check for waiting messages when `core/state` or `display/state` changes and after `message-add`.
- **The log of installations** is filled from `modules/state/install/{moduleName}`: a row when it starts, and how it ended. The message stays in the broker, so an end without a start is an old one and is ignored.
- **Deleting a profile** asks the camera first. If `camera/online` is false or no answer comes, return `cameraOffline` and delete nothing.
- **All writes** go through one thread.

### `radar` and `distance`

**Where:** `backend/features/radar/`, `backend/features/distance/`.

- Delete the reading of settings from the database. Keep the default values in code for the case that no settings have arrived yet.
- `state` replaces the topics `presence` and `status`. On start and when switched off, `present` is false.
- `command/active` pauses measuring inside the running process. Today the camera supervisor stops the whole radar service, remove that part there.
- `radar/command/calibrate` calculates the new values and saves them with `data/command/config-save`. Use them only when the new `radar/config/set` arrives.
- `viewer.py` in `radar` is a debugging tool that reads the serial port itself, so stop the feature first.
- The radar no longer pulses the button of the monitor over GPIO, `display` controls it.
- A pretend sensor (`MIRROR_FAKE_HARDWARE=1`) has one more command, `pretend`, that tells it what to see. It is not in the workflows, `shared/topics.py` has it apart in `FAKE_COMMANDS`, and the gateway allows it only during development.

### `presence`

**Where:** `backend/features/presence/`. The logic in `combiner.py` stays: somebody is present only when both sensors say so.

- A sensor that is offline, switched off or has not reported yet counts as nobody.
- Send `presence/state` on start and only when the value changes.

### `display`

**Where:** `backend/features/display/`. `driver.py` with the monitor control stays.

- `presence/state` true switches the monitor on. False starts the countdown `offDelayS`, a return in time cancels it.
- `command/active` true with nobody at the mirror switches the monitor on and starts the countdown `offDelayS` right away. Somebody coming cancels it.
- Settings that arrive while the monitor is off are remembered and applied when it switches on. A key that is missing is left alone.
- After every change read the real values from the monitor and send them in `state`. When it is off, `state` is only `{"active":false}`. It starts as off.
- The separate topics for brightness, contrast, colors and mode disappear. All of it goes through `data/command/config-save`.

### `camera`

**Where:** `backend/features/camera/`. The largest change, do it alone.

- **Modes** in `mode_controller.py` stay: `idle`, `face`, `gesture`, and `learn` for dev mode. `presence/state` starts and ends them.
- **`event/recognition` with `profileId` null must be sent** when 5 seconds pass without a known face. Today it is never sent and the mirror stays in `scanning`.
- **Dev mode** (`command/mode`) can be `learn`, which says whom it sees, or `gesture`. Nothing changes by itself in it. During development on a Mac the fingers can be pretended.
- **The most similar face** is used, not the first one that is similar enough.
- **The number of fingers** must be the same three times in a row, so that a hand going up to three does not count as two.
- **Two fingers** in `gesture` mode send the event and start `face` again. The hand must go down before two fingers count again.
- **Photos** are files `dataset/{profileId}/{photoId}.jpg`. `photoId` is random and never contains the name of a person. `state/photos` is read from the disk, `createdAt` is the time of the file.
- **Face data** use `profileId` instead of the name.
- **A photo is saved again** in a smaller size, so nothing about the place where it was taken stays in it.
- **Training** that finds no face ends with the error `noFace`. It runs as a separate process, so the camera works in the meantime.
- **`photos-delete`** deletes the folder of the profile, removes the person from the face data and only then answers.
- **Settings** from `config/set` are always used, also after a restart. Today the camera ignores the saved tolerance and resolution.
- **`presenceDriven`** is true after start.
- **Existing photos** need a one-time script: `features/camera/tools/convert_photos.py` copies the folders from names to numbers of the profiles, which the owner has created in the new database first, and gives every file a `photoId`. The old folders stay as they are. Train the profiles afterwards.
- **The live picture** stays on HTTP at `127.0.0.1:8001/stream.mjpg` and is reachable only through the gateway in dev mode. All other HTTP routes of the camera go away.

### `mic`

**Where:** `backend/features/mic/`. It keeps controlling the satellite service of Home Assistant.

- `record` takes at most 30 seconds, pauses the assistant and always starts it again, also after an error. The recording goes into the result, no file is kept.
- The assistant listens after every start of `mic`. Switching it off lasts until the next start.
- `apply-satellite-unit.sh` runs as root and writes the settings into a unit file, so it refuses special characters, and `data` refuses them too.

### `speaker` (new)

**Where:** `backend/features/speaker/`. It only takes its settings, sets the volume of the audio device and reports `state` and `online`. No topic for playing a sound exists yet.

### `scenes`

**Where:** `backend/features/scenes/`. It becomes a small service without a database: it takes `scenes/config/set` and prepares files for the mirror.

- `codegen.py` still writes `MagicMirror/config/pages.js` and `modules.js`. MagicMirror needs them because it loads modules from files when it starts. Write to a temporary file and rename it, so the mirror never reads half a file.
- The id of a module in these files is its `profileModuleId`, as text. Profiles are keyed by `profileId`.
- `module_config()` builds the settings of a module from the keys of its fields: `feeds[0].url` becomes `{"feeds": [{"url": …}]}`. No module has its own code here. A field of a nested setting has the whole path as its key, also in the store and in `fields.json` from the AI workshop, and fixed values belong to the defaults of the module.
- A module that was not in the previous files is loaded with `core/command/module-load`. When it fails or times out, restart the mirror with pm2 and send `restarted` true.
- Send `scenes/state` last, when everything is ready.
- When the received layout is the same as the one already prepared, do nothing but send `state`.
- When the restart itself fails, `restarted` stays false and the reason is in the log.

### `modules`

**Where:** `backend/features/modules/`. The catalog moves to `data`, what stays is everything about the disk.

- `state/install/{moduleName}` always starts with `running`, even when the installation fails right away.
- `modules/state` lists the folders in `MagicMirror/modules/` and the built-in ones in `MagicMirror/defaultmodules/`. Send it on start and after every change. The folders are checked every 10 seconds, because `ai_modules` and people change them too.
- `install` and `description` first ask `data/command/catalog-get`. Keep the current checks: a valid folder name, only `https` addresses on GitHub and GitLab, clean up after a failure.
- `uninstall` first asks `data/command/module-uninstall`. Delete the folder only after the answer `done`, and pass a refusal on unchanged.
- `asset-get` accepts only a plain file name from the folder with screenshots.

### `ai_modules`

**Where:** `backend/features/ai_modules/`. The agent, its instructions and the working folders stay here, the conversations move to `data`.

- Everything is identified by `sessionId`. The name is only used when a module is created.
- `draft-create` adjusts the name with `normalize_name()` before the first file is written, so the folder, the files and the registered module have the same name.
- `draft-create` refuses a name that a module in the catalog already has, with `nameTaken`. Installing would otherwise overwrite that module. `data` checks it in `ai-session-create`: without `moduleId` it is a new module and its name must be free.
- The agent must also write the fields a module needs to be set up into `fields.json` in the working folder. Check the file on install and send it in `catalog-save`. Do not copy it to the mirror.
- `install` runs `npm install` when the module has dependencies, copies the module, then calls `catalog-save`, then `core/command/module-reload`.
- `description` of a conversation is never overwritten by an answer of the agent.
- `file-get` serves only files inside the working folder of that conversation. Resolve the path and compare it, do not search for `..`.
- A preview (`file-get`) may run in the browser of the app, so the gateway sends it with `Content-Security-Policy: sandbox allow-scripts`. It then cannot use the gateway.
- Modules that come with MagicMirror (`defaultmodules/`) cannot be edited, `edit-open` ends with `invalidInput`. The mirror would not load the copy.
- The agent runs with `claude --restricted`: no commands, and files only in its folder.
- The setup chat stays in memory and may only read files.
- **Every answer of the agent ends** with exactly one `{"type":"done"}` or `{"type":"error","error":"failed"}` on the same stream, in the workshop and in the setup chat. In the workshop `done` comes after the answer is saved.

### `core`

**Where:** `MagicMirror/js/profile.js`, with small changes in `app.js` and `main.js`.

- **States:** `asleep`, `scanning`, `user`, `dimming`. Send `core/state` on every change and on start.
- `profileId` is a number everywhere. An unknown person gets the default profile. `core` knows from `data/state/profiles` which one it is, what to call people, and that somebody was deleted.
- **When no recognition comes within 8 seconds**, the person counts as unknown. The camera does not run, or `core` was restarted with somebody in front of the mirror.
- **`command/active` true with nobody at the mirror** shows the default profile and starts the countdown `dimTimeoutS` right away. The state stays `user`, so the picture is not dimmed, and then changes to `asleep`. Somebody coming cancels the countdown.
- **`event/recognition` is ignored while `asleep`.** The camera sends it in dev mode too, and that must not wake the mirror.
- **`scenes/state`:** load the files again when `layoutVersion` differs from the loaded one. Compare for equality only. If the shown profile no longer exists in the files, switch to the default one. A profile without any scenes keeps its name and is shown the scenes of the default one.
- **When settings of a module changed or a module disappeared**, the page of the mirror is opened again, without a restart. New modules are added without it.
- **The active scene** is checked every 10 seconds, so it also changes while nobody moves.
- **`command/message`:** the confirmation must mean that the person could see it. Pass the message to the browser over the socket, let the browser answer after the message is drawn, and only then send the result `done`. If the shown profile is not the one in the command, the state is not `user`, or the browser does not answer within 5 seconds, send `notShown`. Hide the message after `remainingS`, on `message-hide` and when the profile changes. During dimming it stays. The mirror draws it itself, as a text in the middle with darker modules around, so it needs no module.
- **`module-load`** is today's hot load under a new name.
- **`module-reload`** has to drop the old module from Node's cache, stop and start its helper and reload the page. The helper of a module that disappeared from the files is stopped the same way, so a module installed again does not run its old code.
- The temporary settings, such as `dim_timeout_s` from `display/config`, are replaced by `core/config/set`.

### `gateway`

**Where:** `backend/features/gateway/`, with the same structure as a feature. The old `backend/gateway.py` stays until step 24. It is the only thing the app can reach.

- **It remembers** the last value of every `online`, `state` and `config` topic it subscribes to.
- **It never subscribes to `scenes/config/set`**, because of the passwords inside.
- **`ai_modules/stream/setup/{chatId}` goes only to the app that started the chat**, never to the other live connections, because the values may contain passwords. How the app says which live connection is its own is decided in step 20.
- **Results go only to whoever asked**, never to `/api/live`.
- **When a feature is offline**, refuse a command for it at once with `offline`.

A proposal for the HTTP side. The app is not written yet, so names can still change. There are no CORS headers and a command must be sent as `application/json`, so that another website cannot control the mirror:

| Request | Meaning |
|---|---|
| `GET /api/live` | Server-sent events. The first event `snapshot` holds everything remembered as `{topic: payload}`, each following one is `message` with `{"topic","payload"}`. When the broker disappears, an empty `snapshot` comes. |
| `POST /api/{feature}/{command}` | Sends the command. The body is the payload without `requestId`. Only commands on a fixed list are allowed. |
| `GET /api/photos/{photoId}` | A photo, decoded from `camera/result/photo-get`. |
| `GET /api/modules/assets/{file}` | A picture of a module. |
| `GET /api/ai/{sessionId}/files/{path}` | A file of the preview. The path has to stay readable, because `demo.html` loads its other files relative to itself. |
| `GET /api/camera/stream` | The live picture, dev mode only. |

| Result | HTTP |
|---|---|
| `done` | 200 with the result |
| command without a result | 202 |
| `invalidInput` | 400 |
| `notFound` | 404 |
| `nameTaken`, `defaultProfile`, `moduleInUse`, `moduleNotInstalled`, `notShown` | 409 |
| `offline`, `cameraOffline` | 503 |
| `timeout` | 504 |
| `failed` | 500 |

- **Dev mode** has a password that only the gateway checks. Without it refuse calibration, live data, switching sensors, camera modes and the live picture. The password is in the configuration on the mirror, never in the app or the repository.
- **Live data:** while an app has the screen open, repeat the command every 2 seconds. When the last one leaves, send `active` false.
- **Limit** an uploaded photo to 15 MB.

## Order of work

The old and new versions share the prefix `smartmirror/` and some topics keep their name with other data, for example `display/state` and `camera/state`. They cannot run side by side on one broker. The work is done in a branch the owner creates, and the mirror is switched over once, at the end.

The steps, their order and how each one is checked are in `plan.md`. Do one step at a time, stop after it and wait for approval. Never commit, the owner does it.

### Delete at the end

- `backend/data/*.py`, `backend/shared/db.py` and `MqttClient.serve()`,
- HTTP servers in `camera` (except the live picture), `modules`, `ai_modules` and `mic`,
- all topics with `/rpc/`, `smartmirror/control/…`, `smartmirror/profile/…`, `smartmirror/global/…`,
- the WebSocket listener on port 9001,
- `MMM-Profile`, if nothing uses it any more.

### Switching the mirror over

1. Stop everything. Back up the database with its `-wal` and `-shm` files, and the folder with photos.
2. Start `data`, import the store and create the profiles. Then run the script for photos.
3. Install the new units, the broker configuration and the password.
4. Start the broker, then the features in any order.
5. Go through the checklist on the real mirror. If something fails, stop, restore the backup and start the old version.

## Done when

- [ ] The contract tests pass and every variant of every workflow has a test, or a note why it needs real hardware.
- [ ] No feature except `data` opens the database. Check it by searching for `sqlite3` and `shared.db`.
- [ ] No topic is written as text outside `topics.py` and `bus.js`.
- [ ] Every feature can be stopped and started alone, in any order, and works again without restarting the others.
- [ ] After a restart of the broker the mirror recovers by itself.
- [ ] After `kill -9` of any feature its `online` turns false and the app learns about it.
- [ ] A known person, an unknown person, the two fingers gesture and leaving work on the real mirror.
- [ ] A message sent to somebody who is away appears when they come, and its countdown starts only then.
- [ ] A deleted profile leaves no photos, no face data and no rows.
- [ ] A module used by somebody else cannot be uninstalled.
- [ ] Neither logs nor `/api/live` contain a password of a module. The only exception is a setup chat, and only for the app that started it.
- [ ] Nobody can connect to the broker without a password.
- [ ] Home Assistant can still show an answer through `mirror/display/set`.

## Bugs not to carry over

These are in the old code. The new design avoids them, do not copy them back.

- The camera never reports an unknown person, so the mirror stays in `scanning`.
- Settings of a person are never applied to the monitor, because nobody sends the topics it waits for.
- After start the camera ignores saved settings and behaves as if in manual mode.
- The dev mode password is written in the code of the app.
- Module names with spaces or accents are changed only for the folder, so the module does not load.
- Modules from the AI workshop are installed without their packages and without setting fields.
- Editing a store module deletes its name and address in the catalog.
- Every answer of the agent overwrites the description of the module.
- The index of `module_fields` in the development database is damaged, see `database.md`.

## Decisions made while writing this

The owner has seen the workflows, but did not confirm these points one by one. Build them as described and mention them in your summary.

- Radar saves its calibration itself through `data`.
- Waking the mirror from the app sends two commands, one to `display` and one to `core`.
- A crashed sensor counts as nobody at the mirror.
- The countdown of a message keeps running when the person leaves.
- A message stays in the database after it ran out, until somebody deletes it.
- Everything under *Shared code* and the HTTP side of the gateway.

## Open decisions

Do not decide these yourself. Build what is written here and in the workflows, and keep each one easy to change.

| Question | Until it is decided |
|---|---|
| The key `what` in `data/event/changed` may get another name | Use `what`, and write it in one place only |
| `layoutVersion` may stay only in `scenes/state` | Keep it in both. It must change with every change of content and must not repeat after a restart, so `data` calculates it from the content instead of counting |
| What the speaker plays, and whether the volume is shared | Only the settings, shared by everyone |
| `core` may be renamed to `mirror` | Use `core` |
| Whether `config/set` stays in the broker | It stays, all workflows count on it |
| Uninstalling a module that ships with the project | Refuse it with `invalidInput` |
