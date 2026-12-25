# SmartMirror plan v1

This is the step by step plan for building the new version of the mirror. An agent does the steps, the owner checks each one before the next begins.

The plan says **in what order** and **how to check it**. What exactly to build is in the other documents in `docs/v1/`:

| Document | What it is for |
|---|---|
| `workflows.html` | Who sends what to whom. This is the contract. |
| `implementation.md` | Rules for messages, shared code and what changes in every feature. |
| `database.md` | Tables, rules and functions of the database. |

If two documents disagree, stop and ask. Do not pick one.

## How we work

### Rules for the agent

1. **Do one step at a time.** Do only what the step says. When it is finished, stop and wait.
2. **Never touch git history.** No `git add`, `commit`, `push`, `stash`, `reset`, `checkout` or new branches. The owner does all of it. Reading with `git status`, `git diff` and `git log` is fine.
3. **Continue only after the owner writes that the step is approved.** Silence, a question or a comment is not an approval.
4. **When something needs fixing, fix it in the same step** and report again.
5. **Before starting a step, check `git status`.** If there are uncommitted changes you did not expect, ask whose they are and leave them alone.
6. **Do not improve things outside the step.** Write them down in the report.
7. **When a document does not answer something, ask.** Do not invent topics, keys, tables or columns.
8. **Never work on the real mirror or with the original database and photos** before step 23. Use copies.
9. **Keep the structure of features.** New and rewritten features have the same files as the current ones, see *Structure of a feature* in `implementation.md`.
10. **No passwords in files that belong to the repository**, in logs or in the report.

### Dev app

`dev/frontend` is a page for trying out what is finished. It is rewritten in step 9 and gets a new panel in every step that has something to try.

- It talks only to the new gateway, never to the broker, the same way as the real app will.
- The step that adds a panel also adds the commands it needs to the list of the gateway.
- It is a tool for development. Keep it simple, the real app is step 22.
- Devices that a Mac does not have are pretended by the features themselves, with `MIRROR_FAKE_HARDWARE=1`. The page only controls them.

### Report after every step

```
Step N: name
Done:             what works now, in a few sentences
Files:            new, changed and deleted files
Tests:            the command and its result
How to check:     what the owner should run and what they should see
Decisions:        what the documents did not say and how you solved it
Found outside:    problems you noticed and did not touch
```

Say plainly when something does not work or was not tested. A step with a failing test is not finished.

### What the owner does

1. Reads the report and goes through **Check** in the step.
2. Looks at the changes: `git status` for new files, `git diff` for changed ones.
3. Writes what to fix, or approves the step.
4. Commits, and ticks the step in the table below.

## Progress

| | Step | What you can see at the end |
|---|---|---|
| [ ] | [0. Decisions and preparation](#step-0-decisions-and-preparation) | Everything is decided and the branch is ready |
| [ ] | [1. Database: tables and connection](#step-1-database-tables-and-connection) | An empty database with all tables |
| [ ] | [2. Database: settings, profiles and messages for people](#step-2-database-settings-profiles-and-messages-for-people) | The first functions with tests |
| [ ] | [3. Database: scenes, catalog and AI conversations](#step-3-database-scenes-catalog-and-ai-conversations) | All functions of the database |
| [ ] | [4. Database: first start and store import](#step-4-database-first-start-and-store-import) | A new database with a clock and the store |
| [ ] | [5. Shared code for messages](#step-5-shared-code-for-messages) | Two test programs that talk to each other |
| [ ] | [6. Contract tests](#step-6-contract-tests) | A test that watches over the workflows |
| [ ] | [7. `data`: start, settings and profiles](#step-7-data-start-settings-and-profiles) | `data` sends settings to everybody |
| [ ] | [8. `display`](#step-8-display) | The monitor listens to the new settings |
| [ ] | [9. Small gateway: the first complete check](#step-9-small-gateway-the-first-complete-check) | You change the brightness with one request |
| [ ] | [10. `data`: everything else](#step-10-data-everything-else) | All workflows of `data` pass |
| [ ] | [11. `radar`, `distance` and `presence`](#step-11-radar-distance-and-presence) | The mirror knows that somebody is there |
| [ ] | [12. `mic` and `speaker`](#step-12-mic-and-speaker) | Recording and volume work |
| [ ] | [13. Camera: recognition and gesture](#step-13-camera-recognition-and-gesture) | The camera recognizes people by number |
| [ ] | [14. Camera: photos](#step-14-camera-photos) | Photos belong to profiles by number |
| [ ] | [15. `core`: who is at the mirror](#step-15-core-who-is-at-the-mirror) | The mirror switches between people |
| [ ] | [16. `scenes` and layouts on the mirror](#step-16-scenes-and-layouts-on-the-mirror) | Saving a scene changes the mirror |
| [ ] | [17. Messages for people](#step-17-messages-for-people) | A message waits for its person |
| [ ] | [18. `modules`](#step-18-modules) | Installing and uninstalling |
| [ ] | [19. `ai_modules`](#step-19-ai_modules) | A module built by the agent |
| [ ] | [20. Complete gateway](#step-20-complete-gateway) | Every workflow can be started without the app |
| [ ] | [21. Development and installation](#step-21-development-and-installation) | The whole mirror runs on a Mac |
| [ ] | [22. The app](#step-22-the-app) | The app uses only the gateway |
| [ ] | [23. Switching the mirror over](#step-23-switching-the-mirror-over) | The new version on the real mirror |
| [ ] | [24. Deleting old code](#step-24-deleting-old-code) | Only the new version is left |

## Steps

---

### Step 0: Decisions and preparation

Nothing has to be renamed later. **This step belongs to the owner.**

**Do**

- Decide the open questions listed under *Open decisions* in `implementation.md`. The names matter most: `what`, `core` and `display_config`.
- Put the current versions of all documents into `docs/v1/`. `database.md` must contain the table `messages`.
- Create a branch for the new version. The mirror stays on `master` until step 23.
- Back up `backend/data/smartmirror.db` with its `-wal` and `-shm` files, and the folder `backend/var/dataset`.

**Check**

- [ ] The agent reads all documents and answers: what is unclear, what contradicts something else, and which step it sees as the riskiest. It changes no file.

**Stop.** The owner approves the documents and the branch.

---

### Step 1: Database: tables and connection

The new database file exists next to the old one and nothing uses it yet.

**Do**

- `backend/features/data/schema_v1.sql`, exactly as in `database.md`.
- `db.py` with the connection, transactions and version of the schema.
- The path of the new file in `backend/shared/paths.py`, with the environment variable `MIRROR_DATA_DB` to override it.

**Leave alone:** The old database, `backend/shared/db.py` and `backend/data/*.py`.

**Check**

- [ ] Run the tests: `cd backend && python3 -m pytest features/data -q`.
- [ ] Create a database in a temporary folder and list its tables. There are 21, or the number `database.md` says after step 0.
- [ ] Start it twice. The second start changes nothing.
- [ ] `git status` shows only `features/data/` and `paths.py`.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 2: Database: settings, profiles and messages for people

The simpler half of `service.py` works.

**Do**

- `defaults.py` with default values and allowed keys.
- Functions for settings, profiles and messages from *Operations* in `database.md`, with the rules and error codes.
- A test for every rule, not only for the case when all goes well.

**Leave alone:** MQTT. These are plain Python functions.

**Check**

- [ ] The tests pass.
- [ ] Read the names of the tests. You should find: a missing value falls back to the default profile and then to the code, the default profile cannot be deleted, a message that waited for days still has its full time, a second confirmation does not move the first showing.
- [ ] Try to save `offDelayS` 5. It is refused and nothing is saved.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 3: Database: scenes, catalog and AI conversations

The rest of `service.py` works.

**Do**

- Functions for scenes, modules of profiles, the catalog and conversations.
- The rules for installing and uninstalling modules.

**Leave alone:** MQTT.

**Check**

- [ ] The tests pass.
- [ ] You should find tests for: a scene keeps its number after saving, one wrong scene cancels the whole save, a module of another profile cannot be put into a scene, uninstalling a module that somebody else uses is refused, an empty report from `modules` deletes no settings.
- [ ] Listing the catalog does not run one query per module.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 4: Database: first start and store import

A new mirror starts with something to show. The old database is not converted, the owner starts with a new one.

**Do**

- `seed.py` for an empty database.
- `store_import.py` writing to the new tables.

**Leave alone:** The old database.

**Check**

- [ ] Start with an empty database. It has the default profile, the shipped modules and one scene with a clock.
- [ ] Start again. Nothing changes and the ids stay the same.
- [ ] Run the store import. The catalog has about 1,400 modules with their fields, tags and pictures.
- [ ] Run the import again. The ids stay the same and nothing people have set is lost.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 5: Shared code for messages

One place that handles commands, answers, states and crashes. Everything else stands on it, so take your time here.

**Do**

- `backend/shared/topics.py` with all topics.
- `backend/shared/bus.py` as described in `implementation.md`.
- A fake broker for tests.
- `dev/mosquitto.v1.conf`: port 1884, a password, no persistence. The old broker on 1883 is not affected.
- `dev/v1.sh` that starts this broker and, from now on, every finished new feature. The password is created in `dev/var/`.

**Leave alone:** `MqttClient.serve()` and features. They still use the old way.

**Check**

- [ ] The tests pass.
- [ ] Start `dev/v1.sh` and watch all messages in another window: `mosquitto_sub -p 1884 -u mirror -P <password> -t 'smartmirror/#' -v`.
- [ ] Run the two test programs. You see a command and one answer with the same `requestId`.
- [ ] Send the same command twice with the same `requestId`. It is done only once.
- [ ] Kill one program with `kill -9`. Its `online` turns `false`.
- [ ] Restart the broker. Both programs send their state again.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 6: Contract tests

The code cannot drift away from the workflows without anybody noticing.

**Do**

- `backend/tests/test_contract.py` as described in `implementation.md`.
- A helper that turns one variant of a workflow into a test.

**Check**

- [ ] The tests pass.
- [ ] Rename one topic in `topics.py` for a moment. The test fails and says which one. Put it back.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 7: `data`: start, settings and profiles

The first real feature on the new messages.

**Do**

- `mqtt.py` and `daemon.py` for `data`.
- The start, sending of settings, commands for settings and profiles.
- Add it to `dev/v1.sh`.

**Leave alone:** Scenes, catalog, conversations and messages. They come in step 10.

**Check**

- [ ] Start `dev/v1.sh`. You see `data/online`, the list of profiles and `config/set` for every feature that has settings.
- [ ] Send `data/command/config-save` with `mosquitto_pub`. You get one answer and one new `config/set`.
- [ ] Send `core/state` with another profile. `display/config/set` and `core/config/set` change.
- [ ] Restart only `data`. It sends the same again.
- [ ] Compare with the workflows *Data sends out the settings*, *Save a setting* and *Reset to defaults*.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 8: `display`

The first feature with a device.

**Do**

- Rewrite `display` for the new topics.
- A pretend monitor for development, switched on with `MIRROR_FAKE_HARDWARE=1`. It remembers the values and writes them to the log. Later steps use the same switch for other devices.
- Replace the old tests of `display`.

**Leave alone:** Other features. From this step on the old version runs only on `master`.

**Check**

- [ ] Start `dev/v1.sh`. `display/state` says it is off.
- [ ] Send `presence/state` with `true`. The monitor switches on and reports real values.
- [ ] Send `false`. It switches off after `offDelayS`.
- [ ] Send `display/command/active` with `true` while nobody is there. It switches on and after `offDelayS` off again.
- [ ] Change the brightness through `data`. `display/state` shows the new value.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 9: Small gateway: the first complete check

The whole way works once: request, gateway, `data`, database, `display` and back. **If the design has a mistake, it shows here.** Do not continue until everything in the check works.

**Do**

- A new gateway with only `GET /api/live` and `POST /api/{feature}/{command}`.
- The list of allowed commands contains only settings and profiles for now. Later steps add theirs, see *Dev app*.
- It listens on port 8100 during development.
- Refuse a command at once when the feature is offline.
- Rewrite `dev/frontend` for this gateway: the live messages, which features run, settings and profiles. Reuse its look. Start it from `dev/v1.sh`.

**Leave alone:** The old gateway on port 8000. The simulator of the old `dev/run.sh` stops working in this branch, that is expected.

**Check**

- [ ] Open the live connection: `curl -N http://127.0.0.1:8100/api/live`. The first message holds everything known.
- [ ] In another window save brightness 60 with `POST /api/data/config-save`. You get an answer, and the live window shows the new state of the monitor.
- [ ] Stop `data` and try again. You get the error `offline` at once.
- [ ] Start `data`. The live window shows it is back and saving works.
- [ ] Watch the broker. The live window never shows `scenes/config/set`.
- [ ] Do the same in the dev app: create a profile, change the brightness and see the monitor report it.

This is a good moment to talk about the app. Its work can start now, because it is clear how it talks to the gateway.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 10: `data`: everything else

`data` is complete.

**Do**

- Commands for scenes, modules of profiles, the catalog, conversations and messages for people.
- The report of installed modules from `modules/state`.
- Deleting a profile together with the camera. Use a pretend camera in the tests.
- Dev app: deleting a profile, browsing the catalog and sending messages to people.

**Leave alone:** Other features.

**Check**

- [ ] The tests cover every variant of the workflows in *Profiles*, *Scenes*, *Module store* and *AI workshop* from the side of `data`.
- [ ] Save a scene with `mosquitto_pub`. `scenes/config/set` contains it.
- [ ] Delete a profile while no camera is running. You get `cameraOffline` and the profile is still there.
- [ ] Search the logs for a password you entered into a module. It is not there.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 11: `radar`, `distance` and `presence`

Sensors and the decision whether somebody is at the mirror.

**Do**

- Rewrite all three features.
- Pretend sensors for development that can be told what to see.
- Calibration of the radar saved through `data`.
- Remove switching of the radar service from the camera.
- Dev app: the pretend sensors (somebody comes, leaves), the live map of the radar, calibration.

**Leave alone:** The rest of the camera.

**Check**

- [ ] Let only one pretend sensor see somebody. `presence/state` stays `false`.
- [ ] Let both see somebody. It turns `true` and the monitor switches on.
- [ ] Kill the radar. It turns `false`.
- [ ] Ask for live data and stop renewing. It ends after 6 seconds.
- [ ] Run the calibration. The new values come back through `radar/config/set`.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 12: `mic` and `speaker`

The two smaller audio features.

**Do**

- Rewrite `mic`.
- Create `speaker` with settings, state and nothing more.
- Dev app: a test recording that can be played, and the volume.

**Leave alone:** What the speaker plays.

**Check**

- [ ] Ask for a recording of 5 seconds. It arrives in the answer and you can play it.
- [ ] Make the recording fail. The assistant is started again anyway.
- [ ] Change the volume through `data`. `speaker/state` shows it.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 13: Camera: recognition and gesture

The first half of the camera. On a Mac it uses the webcam.

**Do**

- Modes, recognition, the gesture, the state and settings.
- The profile number instead of the name.
- The dev mode that ends by itself after 20 seconds.
- Dev app: the live picture, whom the camera sees and the gesture.

**Leave alone:** Photos. They come in the next step.

**Check**

- [ ] Stand in front of the webcam with a trained face. You see your `profileId`.
- [ ] Cover your face. After 5 seconds you see `profileId` null. The old version never sent this.
- [ ] Show two fingers. The search starts again. If the gesture cannot run on your Mac, the tests cover it and it is checked in step 23.
- [ ] Change the tolerance, restart the camera. It uses the saved value.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 14: Camera: photos

The camera owns the photos and the old ones can be moved.

**Do**

- Adding, taking, showing and deleting photos, training.
- Deleting all photos of a profile.
- A script that renames the old folders and photos, working on a copy.
- Remove the HTTP routes of the camera except the live picture.
- Dev app: adding, taking and deleting photos and training, so that a new face can be tried from start to end.

**Leave alone:** The original folder with photos.

**Check**

- [ ] Add a photo, show it and delete it. The list changes every time.
- [ ] Run the script on a copy of your photos. Every folder is a number and no file name contains a name of a person.
- [ ] Train and let the camera recognize you.
- [ ] Delete a profile through `data`. The photos, the face data and the profile are gone.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 15: `core`: who is at the mirror

The mirror follows presence and recognition.

**Do**

- `MagicMirror/js/bus.js` with the same rules as in Python.
- The states `asleep`, `scanning`, `user` and `dimming` with `profileId`.
- Its own settings and the commands to wake up and go to sleep.
- Dev app: the state of the mirror, waking it up and putting it to sleep.

**Leave alone:** Loading of scenes. The mirror still shows the files it has.

**Check**

- [ ] Open the mirror in a browser and send the presence and recognition by hand. The state changes as in *Somebody comes to the mirror* and *The person leaves*.
- [ ] Come back during dimming. The same person continues.
- [ ] Send an unknown person. The default profile is shown.
- [ ] Wake the mirror while nobody is there. It falls asleep after `dimTimeoutS`.
- [ ] Send a recognition while it is asleep. Nothing happens.
- [ ] Restart the broker. `core` reports its state again.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 16: `scenes` and layouts on the mirror

The mirror shows what is in the database.

**Do**

- Rewrite `scenes` without a database.
- Loading of new layouts, the live preview and adding a new module in `core`.
- Dev app: scenes of a profile and the preview.

**Check**

- [ ] Save a scene. The mirror changes without a restart.
- [ ] Add a module that has never been on the mirror. It appears without a restart.
- [ ] Make a module fail to load. The mirror restarts and `restarted` is `true`.
- [ ] Restart only `core`. It loads the same layout.
- [ ] Open the preview and close the window without ending it. After 90 seconds the mirror returns to normal.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 17: Messages for people

A message really appears before its countdown starts.

**Do**

- Showing and hiding of messages in `core`.
- The confirmation that comes from the browser after the message is drawn.
- Dev app: which messages are waiting and which were seen.

**Check**

- [ ] Send a message for 60 seconds to somebody who is not there. Wait two minutes. Nothing is shown and `firstShownAt` is empty.
- [ ] Let the person come. The message appears for the full 60 seconds.
- [ ] Send another one, leave after 20 seconds and come back after 10. It is shown for about 30 more.
- [ ] Close the browser of the mirror and let the person come. The message keeps waiting.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 18: `modules`

The store works on the new messages.

**Do**

- Rewrite `modules` without a database and without HTTP.
- Dev app: installing and uninstalling with the progress.

**Leave alone:** `ai_modules`.

**Check**

- [ ] Install a small module from the store and watch the progress. It is then marked as installed.
- [ ] Add it to two profiles and uninstall it from one. It is refused and you see who uses it.
- [ ] Remove it from the other profile and uninstall it. The folder is gone.
- [ ] Delete a folder of a module by hand and restart `modules`. The settings stay in the database.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 19: `ai_modules`

The AI workshop works on the new messages.

**Do**

- Rewrite `ai_modules` with conversations in `data`.
- Names adjusted at the beginning, packages, setting fields and loading of a new version.
- Dev app: a conversation with the agent and the preview of the module.

**Check**

- [ ] Create a module with a space and an accent in its name. After installing it appears on the mirror.
- [ ] Ask for a module that needs a setting. After installing the catalog contains the field.
- [ ] Restart the feature in the middle and send another message. The agent remembers the conversation.
- [ ] Edit a store module and install it. Its name and address in the catalog are unchanged.
- [ ] Ask for a file outside the working folder. It is refused.
- [ ] Create a module with the name of a module from the store. It is refused with `nameTaken`.
- [ ] Make the agent fail. The stream ends with `error`.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 20: Complete gateway

The app will have everything it needs.

**Do**

- What the earlier steps have not added yet: commands, photos, pictures of modules, the preview of a module, the live camera picture.
- The password for dev mode and repeating of live data.
- The limit for photos.

**Check**

- [ ] Go through the workflows that start with *Request from the app* and start each with `curl`. The agent prepares the commands in a script.
- [ ] Try dev mode without the password. It is refused.
- [ ] Send a command that is not on the list. It is refused.
- [ ] Add a password to a module and search for it in the live connection. It is not there.
- [ ] Open two live connections and start a setup chat from one. The other one does not see it.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 21: Development and installation

Starting and installing no longer needs anything old.

**Do**

- Make `dev/run.sh` start the new version, delete `dev/v1.sh`.
- Go through the dev app and remove what is no longer needed.
- `setup.sh`, units for `data` and `speaker`, `deploy.sh`.
- The broker with a password and its own user for Home Assistant.

**Leave alone:** The real mirror.

**Check**

- [ ] Run `dev/run.sh` in a fresh copy of the repository. Everything starts.
- [ ] Go through a whole day in the dev app: arrival, a message, leaving.
- [ ] Read the installation scripts before they run on the mirror for the first time.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 22: The app

The app no longer connects to the broker. **It needs its own plan**, this step only says when it has to be ready.

**Do**

- Write a separate plan for `frontend/`, screen by screen.
- Remove MQTT from the app.

**Check**

- [ ] Close port 9001. The app still works.
- [ ] Go through every screen of the app on a phone.

It can run at the same time as steps 10 to 21. It must be finished before step 23.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 23: Switching the mirror over

The mirror runs the new version, and you can go back at any time.

**Do**

- The agent writes the exact list of commands, including the way back.
- **The owner runs them**, or explicitly lets the agent do it.
- Follow *Switching the mirror over* in `implementation.md`.

**Leave alone:** The backup and the old version. Keep both.

**Check**

- [ ] Go through *Done when* in `implementation.md` on the real mirror.
- [ ] Try what could not be tried on a Mac: the monitor, both sensors, the gesture, the speaker and the assistant.
- [ ] Restart the whole mirror. It starts by itself.
- [ ] Leave it running for a few days before the last step.

**Stop.** Report and wait for approval. The owner commits.

---

### Step 24: Deleting old code

Nobody can use the old way by mistake.

**Do**

- Delete everything under *Delete at the end* in `implementation.md`.
- Update `README.md`, `backend/README.md` and `CLAUDE.md`.

**Leave alone:** The backup of the old database and photos.

**Check**

- [ ] Search for `sqlite3`, `shared.db`, `/rpc/` and `9001`. Nothing old is left.
- [ ] All tests pass.
- [ ] Install the mirror from the branch once more with `deploy.sh`.

**Stop.** Report and wait for approval. The owner commits.
