# SmartMirror database schema v1

This document is the specification of the new SmartMirror database and the work order for the agent who builds it. The database is one SQLite file with 21 tables, and only one feature, `data`, opens it.

**Status:** the schema design is frozen as v1. Nothing described here exists in the code yet. The code still runs on the old database, described in `backend/shared/db.py`.

## Contents

1. [Your task](#your-task)
2. [Principles](#principles)
3. [Conventions](#conventions)
4. [Relations](#relations)
5. [Tables](#tables)
6. [Default settings](#default-settings)
7. [Rules outside the schema](#rules-outside-the-schema)
8. [Operations](#operations)
9. [First start](#first-start)
10. [Converting the old database](#converting-the-old-database)
11. [SQL](#sql)
12. [Done when](#done-when)
13. [Open decisions](#open-decisions)

## Your task

Build the database layer of the new `data` feature next to the old code. The old database and the features that use it must keep working until a later task switches them over.

### Build

Put everything in `backend/features/data/`. Follow the repository pattern: SQL is separate from business rules, and both are separate from the transport. The names of files and the structure of a feature are under *Structure of a feature* in `implementation.md`.

| File | Contents |
|---|---|
| `schema_v1.sql` | The SQL from this document, unchanged. |
| `db.py` | Connection, transactions and the migration runner. Start from `backend/shared/db.py`, which already solves threads and locking. |
| `defaults.py` | Default settings and the list of allowed keys per device. |
| `store/` | One module per group of tables. SQL only, no rules. |
| `service.py` | The functions listed under [Operations](#operations). All rules live here. |
| `seed.py` | First start of an empty database. |
| `store_import.py` | The store import, a copy of `features/modules/store_import.py` that writes to the new schema. The original stays. It is still started by hand. |
| `convert.py` | One-time conversion of the old database. |
| `tests/` | Tests for everything above. |

Suggested order: schema and `db.py`, then defaults and seed, then store and service, then the import, then the conversion. Write the tests along with each step.

### Database file

- The file keeps its name, `smartmirror.db`, but moves to `backend/var/`. The old one stays in `backend/data/` until the old code is deleted. Add its path to `backend/shared/paths.py` with an environment variable to override it, as the other paths have.
- `backend/var/` is already in `.gitignore`, including the `-shm` and `-wal` companions.
- Record this schema as version 1 in `schema_migrations`. Later changes are new migrations. Never edit a released one.

### Do not do

- Do not change or delete the old database, `backend/shared/db.py` or the old `backend/data/*.py` modules.
- Do not touch the other features, the gateway, the frontend or MagicMirror.
- Do not write the MQTT part of `data`. It is a separate task. The topic names below only show what each function is for.
- Do not rename tables or columns and do not add any. If something does not work out, stop and ask.
- Do not commit any database file, and do not print `valuesJson` to logs or test output.

## Principles

- **Only the `data` feature opens the database.** Every other feature and the app read and write through its MQTT topics.
- **`data` distributes settings.** After a change it sends the new configuration to `smartmirror/{feature}/config/set`. Features never ask the database for it.
- **People are identified by `profileId`.** The name is for display only and can change at any time.
- **Photos are not in the database.** The `camera` feature owns them as files at `dataset/{profileId}/{photoId}.jpg`.
- **Module settings may contain passwords** (`profile_modules.valuesJson`). Do not log them, and do not commit a database with real data.

## Conventions

| Topic | Rule |
|---|---|
| Names | Tables use `snake_case`, columns and setting keys use `camelCase`. |
| Ids | `integer` ids are `INTEGER PRIMARY KEY AUTOINCREMENT`, so a number is never reused. |
| boolean | Stored as `INTEGER`, 0 or 1. |
| datetime | Stored as `TEXT` in UTC, `YYYY-MM-DDTHH:MM:SSZ`, for example `2026-12-23T17:30:00Z`. The same text goes into messages, nothing is converted. In SQL it is `strftime('%Y-%m-%dT%H:%M:%SZ', 'now')`, never `datetime('now')`. |
| Null | A text column marked "no" holds an empty string when there is no value. |
| JSON | Stored as `TEXT` with valid JSON. |
| Foreign keys | `PRAGMA foreign_keys = ON` must be set on every connection. |
| Connections | One connection per thread, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=15000`. |
| Transactions | Every operation that writes runs in one `BEGIN IMMEDIATE` transaction. It is saved whole or not at all. |
| Module setting keys | Keys inside `valuesJson` and `module_fields.key` belong to the module, for example `calendarID`. Never convert them to another style. |

## Relations

```mermaid
erDiagram
    profiles ||--o{ display_config : "profileId"
    profiles ||--o{ core_config : "profileId"
    profiles ||--o{ messages : "profileId"
    profiles ||--o{ scenes : "profileId"
    scenes ||--o{ scene_modules : "sceneId"
    profile_modules ||--o{ scene_modules : "profileModuleId"
    profiles ||--o{ profile_modules : "profileId"
    module_catalog ||--o{ profile_modules : "moduleId"
    ai_module_sessions |o--o{ module_catalog : "aiModuleSessionId"
    module_catalog ||--o{ module_fields : "moduleId"
    module_catalog ||--o{ module_tags : "moduleId"
    module_catalog ||--o{ module_images : "moduleId"
    module_catalog ||--o{ module_screenshots : "moduleId"
    ai_module_sessions ||--o{ ai_module_messages : "sessionId"
```

| Column | References | When the referenced row is deleted |
|---|---|---|
| `display_config.profileId` | `profiles.id` | The row is deleted too. |
| `core_config.profileId` | `profiles.id` | The row is deleted too. |
| `messages.profileId` | `profiles.id` | The row is deleted too. |
| `scenes.profileId` | `profiles.id` | The row is deleted too. |
| `scene_modules.sceneId` | `scenes.id` | The row is deleted too. |
| `scene_modules.profileModuleId` | `profile_modules.id` | The row is deleted too. |
| `profile_modules.profileId` | `profiles.id` | The row is deleted too. |
| `profile_modules.moduleId` | `module_catalog.id` | The row is deleted too. |
| `module_catalog.aiModuleSessionId` | `ai_module_sessions.id` | The reference is set to NULL. |
| `module_fields.moduleId` | `module_catalog.id` | The row is deleted too. |
| `module_tags.moduleId` | `module_catalog.id` | The row is deleted too. |
| `module_images.moduleId` | `module_catalog.id` | The row is deleted too. |
| `module_screenshots.moduleId` | `module_catalog.id` | The row is deleted too. |
| `ai_module_messages.sessionId` | `ai_module_sessions.id` | The row is deleted too. |

## Tables

### Devices

All device tables store one setting per row. Each `key` is unique in its table, or unique per profile where `profileId` exists.

- **Shared by everyone:** camera, radar, distance, microphone and speaker.
- **Per person:** monitor and mirror. A key the person has not set falls back to the default profile.

#### `camera_config`

Rotation, resolution, image and face recognition strictness. One row is one setting.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `key` | text | no | What is being set, for example framerate. |
| `value` | JSON | no | The value, for example 15. |

Keys: `rotation`, `resolutionWidth`, `resolutionHeight`, `framerate`, `recognitionTolerance`, `brightness`, `contrast`, `saturation`, `sharpness`, `autoExposure`, `exposureTimeUs`, `exposureValue`, `autoWhiteBalance`, `awbMode`, `analogueGain`, `noiseReduction`.

#### `radar_config`

Detection zone, range, smoothing and ignored spots. One row is one setting.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `key` | text | no | What is being set, for example maxRangeMm. |
| `value` | JSON | no | The value, for example 6000. |

Keys: `zone`, `xOffset`, `invertX`, `enterFrames`, `maxRangeMm`, `minSpeed`, `alpha`, `deadbandMm`, `exclusions`.

#### `display_config`

Brightness, contrast, colours and the delay before the monitor turns off. Each person can have their own. One row is one setting.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `profileId` (FK) | integer | no | Whose setting it is. Whatever a person has not set falls back to the default profile. |
| `key` | text | no | What is being set, for example brightnessDay. |
| `value` | JSON | no | The value, for example 80. |

Keys: `brightnessDay`, `contrast`, `red`, `green`, `blue`, `preset`, `mode`, `offDelayS`.

#### `core_config`

How long after leaving the mirror dims. Each person can have their own. One row is one setting.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `profileId` (FK) | integer | no | Whose setting it is. Whatever a person has not set falls back to the default profile. |
| `key` | text | no | What is being set, for example dimTimeoutS. |
| `value` | JSON | no | The value, for example 30. |

Keys: `dimTimeoutS`.

#### `distance_config`

Threshold, range and averaging of the distance sensor. One row is one setting.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `key` | text | no | What is being set, for example warnCm. |
| `value` | JSON | no | The value, for example 30. |

Keys: `warnCm`, `maxRangeCm`, `avgWindowMs`, `absentAfterN`.

#### `mic_config`

Device, satellite name, wake word and sensitivity. One row is one setting.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `key` | text | no | What is being set, for example wakeWord. |
| `value` | JSON | no | The value, for example ok_nabu. |

Keys: `device`, `satelliteName`, `wakeWord`, `inputGain`.

#### `speaker_config`

Audio output and volume. One row is one setting.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `key` | text | no | What is being set, for example volume. |
| `value` | JSON | no | The value, for example 60. |

Keys: `device`, `volume`.

### Profiles

#### `profiles`

People the mirror knows.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique profile number. Never reused after deletion. |
| `name` | text | no | Name, for display only. Can be changed any time. |
| `isDefault` | boolean | no | The profile used for an unrecognized person. Only one can be the default. |
| `createdAt` | datetime | no | When the row was created. |

- `isDefault`: exactly one profile is the default. The database prevents two, `service.py` prevents deleting the last one.
- `name` is unique, so two people cannot be mixed up in the app.

#### `messages`

Messages waiting for a person or already shown to them on the mirror.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `profileId` (FK) | integer | no | Who the message is for. |
| `text` | text | no | What the message says. |
| `durationS` | integer | no | How many seconds it stays on the mirror, counted from the first time it is shown. |
| `createdAt` | datetime | no | When the row was created. |
| `firstShownAt` | datetime | yes | When the mirror confirmed it was really shown for the first time. NULL while it is waiting. |

- `text` must not be empty and `durationS` must be greater than 0.
- A message that has run out stays in the table, so the app can show that the person saw it. Only the user deletes it.

### Scenes

#### `scenes`

Scenes of a person and when each one applies. When two overlap, the one that started later wins.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `profileId` (FK) | integer | no | Whose scene it is. |
| `label` | text | no | Scene name shown in the app. |
| `fromCron` | text | yes | When the scene starts. NULL for the default scene. |
| `toCron` | text | yes | When the scene ends. NULL for the default scene, which is shown when no other scene applies. |

- At most one default scene per profile, that is a row with `fromCron` and `toCron` set to NULL (partial unique index).
- Saving updates existing rows instead of recreating them, so scene ids stay stable.

#### `scene_modules`

Which modules are in which scene and where on the mirror.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `sceneId` (FK) | integer | no | Which scene it belongs to. |
| `profileModuleId` (FK) | integer | no | Which of the person's modules it is. |
| `position` | text | no | Place on the mirror, for example top_left. |
| `sort` | integer | no | Order when several modules share one place. |

- Both references must belong to the same profile. The database cannot check it, `service.py` must.

#### `profile_modules`

Modules a person has added, with their own settings. The same module can be added more than once.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `profileId` (FK) | integer | no | Who it belongs to. |
| `moduleId` (FK) | integer | no | Which catalog module it is. |
| `valuesJson` | JSON | no | Module settings. May contain passwords. |
| `placement` | text | no | region or overlay. |
| `createdAt` | datetime | no | When the row was created. |

- There is no unique constraint on `profileId` + `moduleId`: one person can add the same module several times with different settings.
- `valuesJson` keys match `module_fields.key`. Other keys the module supports are allowed too.

### Modules

#### `module_catalog`

Every module that can be installed.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `moduleName` | text | no | Unique name and folder on disk. |
| `labelCs` | text | no | Czech name. |
| `labelEn` | text | no | English name. |
| `descriptionCs` | text | no | Czech description. |
| `descriptionEn` | text | no | English description. |
| `category` | text | no | Category. |
| `source` | text | no | custom, installed, community or ai. |
| `repoUrl` | text | no | Where it is downloaded from. |
| `maintainer` | text | no | Author. |
| `stars` | integer | yes | GitHub stars. |
| `installedAt` | datetime | yes | When it was installed. NULL when it is not on disk. |
| `aiModuleSessionId` (FK) | integer | yes | The conversation it was built in. If that is deleted, the reference is only cleared. |

- `moduleName` is unique.
- `repoUrl` is an empty string when the module cannot be downloaded.
- `source`: `custom` ships with the project, `installed` was downloaded from the store, `community` is in the store but not installed, `ai` was built in the AI workshop.

#### `module_fields`

What can be configured on a module. The app builds its form from this.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `moduleId` (FK) | integer | no | Which catalog module it belongs to. |
| `key` | text | no | Field name. |
| `labelCs` | text | no | Czech label. |
| `labelEn` | text | no | English label. |
| `required` | boolean | no | Whether the field is required. |
| `fieldType` | text | no | Kind of field. |
| `placeholder` | text | no | Sample value. |
| `help` | text | no | Help text. |
| `optionsJson` | JSON | yes | Choices to pick from. |
| `sort` | integer | no | Order. |

- `moduleId` + `key` is unique.

#### `module_tags`

Tags for searching the store.

| Column | Type | Null | Description |
|---|---|---|---|
| `moduleId` (PK, FK) | integer | no | Which catalog module it belongs to. |
| `tag` (PK) | text | no | Tag. |

#### `module_images`

Addresses of images on the internet.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `moduleId` (FK) | integer | no | Which catalog module it belongs to. |
| `url` | text | no | Image address. |
| `caption` | text | no | Caption. |
| `sort` | integer | no | Order. |

#### `module_screenshots`

Our own module screenshots stored on disk.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `moduleId` (FK) | integer | no | Which catalog module it belongs to. |
| `assetPath` | text | no | File on disk. |
| `caption` | text | no | Caption. |
| `sort` | integer | no | Order. |

### AI workshop

#### `ai_module_sessions`

One conversation per module built in the AI workshop.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `status` | text | no | draft while being edited, installed when finished. |
| `name` | text | no | Unique module name. |
| `description` | text | no | What the module should do, as entered when it was created. |
| `claudeSessionId` | text | yes | Conversation ID in Claude Code. |
| `createdAt` | datetime | no | When the row was created. |

- `name` is unique: one conversation per module for its whole life, including later edits.

#### `ai_module_messages`

Contents of the conversations.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | integer | no | Unique row number. |
| `sessionId` (FK) | integer | no | Which conversation it belongs to. |
| `role` | text | no | user, assistant or sys. |
| `text` | text | no | Message text. |
| `createdAt` | datetime | no | When the row was created. |

### Technical tables

#### `module_install_jobs`

Not linked to anything, it knows the module only by name.

| Column | Type | Null | Description |
|---|---|---|---|
| `id` (PK) | text | no | Unique job identifier. |
| `moduleName` | text | no | Module being installed. |
| `status` | text | no | Running, done or failed. |
| `phase` | text | no | Installation phase. |
| `percent` | integer | no | How much is done. |
| `startedAt` | datetime | no | Start. |
| `finishedAt` | datetime | yes | End. |
| `error` | text | yes | Error text. |

- Deliberately has no foreign key, so a failed install can still be shown after its catalog row is gone.

#### `schema_migrations`

Which structure changes have already run.

| Column | Type | Null | Description |
|---|---|---|---|
| `version` (PK) | integer | no | Change number. |
| `appliedAt` | datetime | no | When it ran. |

## Default settings

Default values live in code, in `defaults.py`. The tables hold only what somebody changed, so a new database has empty device tables. A new key can then be added without a migration.

A value is resolved in this order. The first one found wins:

1. the row of the person, for `display_config` and `core_config`,
2. the row of the default profile, for the same two tables, or the only row for shared devices,
3. the default in code.

Resetting a device deletes its rows. For `display_config` and `core_config` it deletes only the rows of the given profile.

| Table | Defaults |
|---|---|
| `camera_config` | `rotation` 180, `resolutionWidth` 640, `resolutionHeight` 480, `framerate` 15, `recognitionTolerance` 0.5, `brightness` 0.0, `contrast` 1.0, `saturation` 1.0, `sharpness` 1.0, `autoExposure` true, `exposureTimeUs` null, `exposureValue` 0.0, `autoWhiteBalance` true, `awbMode` "Auto", `analogueGain` null, `noiseReduction` "Fast" |
| `radar_config` | `zone` {"x":400,"y":1500}, `xOffset` 0, `invertX` false, `enterFrames` 3, `maxRangeMm` 6000, `minSpeed` 0, `alpha` 0.3, `deadbandMm` 60, `exclusions` [] |
| `distance_config` | `warnCm` 30, `maxRangeCm` 400, `avgWindowMs` 1000, `absentAfterN` 3 |
| `mic_config` | `device` "default", `satelliteName` "Smart Mirror", `wakeWord` "ok_nabu", `inputGain` 80 |
| `display_config` | `brightnessDay` 80, `offDelayS` 30 |
| `core_config` | `dimTimeoutS` 30 |
| `speaker_config` | `device` "default", `volume` 60 |

`contrast`, `red`, `green`, `blue`, `preset` and `mode` in `display_config` have no default. When nobody set them, leave them out of the result, so the monitor keeps its own value.

A key that is not in the list for its device is refused. `offDelayS` must be between 30 and 300.

## Rules outside the schema

The database cannot check these. They belong in `service.py`.

### Which scene is shown

1. Only the scenes of the current profile are considered.
2. If several apply at the same time, the one that started later wins.
3. If none applies, the default scene is shown.

`data` only stores the scenes. The mirror decides which one to show, so there is nothing to build for this rule here.

### Positions

`scene_modules.position` is one of `top_bar`, `top_left`, `top_center`, `top_right`, `upper_third`, `middle_center`, `lower_third`, `bottom_left`, `bottom_center`, `bottom_right`, `bottom_bar`.

### Showing a message

A message must really appear in front of the person. Sending it to the mirror is not enough.

1. A new message waits with `firstShownAt` set to NULL. The countdown is not running, no matter how long it waits.
2. A message is active when `firstShownAt` is NULL, or when `firstShownAt` plus `durationS` is still in the future.
3. `data` sends the active messages only when the mirror shows the profile of the person (`core/state` has `mode` `user` and that `profileId`) and the monitor is on (`display/state` has `active` true).
4. It sends the remaining time, not the full one. For a message that was never shown the remaining time is `durationS`.
5. When the mirror confirms that the message is visible, `data` sets `firstShownAt`, but only if it is still NULL. A later confirmation never moves it.
6. Without a confirmation nothing is written. The message stays waiting and is sent again the next time the person is at the mirror.
7. The countdown keeps running when the person walks away. If they come back in time, the message is shown for the rest of it.

Build the functions. Watching the topics and sending the messages belong to the MQTT task.

### Deleting a profile

1. The default profile cannot be deleted.
2. `data` asks the `camera` feature to delete the photos of the profile.
3. After the camera confirms, `data` deletes the profile. Its scenes, modules, messages and settings go with it.
4. If the camera is offline, nothing is deleted.

Build only step 1 and the deletion in step 3. The conversation with the camera belongs to the MQTT task.

### Which modules are installed

A module is installed when `installedAt` is not NULL. The `modules` feature reports the folders it has on disk, and `data` copies that into the catalog:

- **Reported and known:** set `installedAt` if it is NULL. Change `source` from `community` to `installed`.
- **Not reported:** set `installedAt` to NULL and change `source` from `installed` to `community`. Leave `custom` modules alone, they ship with the project.
- **Reported but unknown:** ignore it and write a log line.

This report must never delete anything. One wrong report would otherwise cost people their settings and passwords.

### Uninstalling a module

1. If any other profile has the module, the uninstall is refused with `moduleInUse` and nothing is deleted. It counts even if the other profile has the module in no scene. The default profile counts like any other.
2. Otherwise `data` deletes every copy of the module the person has, including their settings, and with them its places in scenes. The `modules` feature then deletes the folder from disk.
3. A module with a `repoUrl` stays in the catalog and can be installed again. A module without one is removed from the catalog.

### Installing a module from the AI workshop

- A new module gets `source` `ai`. An existing one keeps its `source`.
- Only the values that were sent are written. A store module that was edited must keep its name, `repoUrl` and author.
- `installedAt` is set if it is NULL, because the module is already on disk.
- If only `moduleName` and `sessionId` are sent, the conversation is connected to the module and nothing else changes. This happens when a store module is opened for editing for the first time.
- If setting fields are sent, they replace the previous ones.
- The answers of the agent never change the description of the conversation.

## Operations

These are the functions of `service.py`. Each one returns plain data and raises an error with a code when it refuses. The MQTT task will turn them into `smartmirror/data/command/...` and `smartmirror/data/result/...`. Names in inputs and outputs use `camelCase`, and ids carry the name of what they identify, for example `sceneId`.

### Settings

| Topic | Input | What it does | Returns |
|---|---|---|---|
| `config-save` | `device`, `profileId`, `values` | Adds or updates the sent keys and leaves the others alone. `profileId` is required for `display` and `core` and refused for the rest. | nothing |
| `config-reset` | `device`, `profileId` | Deletes the rows, see [Default settings](#default-settings). | nothing |
| none | `device`, `profileId` | Resolves the full configuration for `config/set`. | the settings |

`device` is the name of the feature: `camera`, `radar`, `distance`, `mic`, `speaker`, `display` or `core`.

### Profiles

| Topic | Input | What it does | Returns |
|---|---|---|---|
| `state/profiles` | none | Lists all profiles, the default one first. | `profileId`, `name`, `isDefault`, `createdAt` |
| `profile-create` | `name` | Creates a profile. The name is trimmed and must not be empty or taken. | `profileId` |
| `profile-update` | `profileId`, `name` | Renames it. | nothing |
| `profile-delete` | `profileId` | Deletes it with everything that belongs to it. | nothing |

### Messages

| Topic | Input | What it does | Returns |
|---|---|---|---|
| `message-add` | `profileId`, `text`, `durationS` | Saves a waiting message. | `messageId` |
| `message-list` | `profileId` | Lists all messages of the profile, the newest first. | `messages` |
| `message-delete` | `messageId` | Deletes it. | nothing |
| none | `profileId` | Finds the active messages, the oldest first, with the seconds that remain. | `messageId`, `profileId`, `message`, `remainingS` |
| none | `messageId` | Records that the message was shown, see [Showing a message](#showing-a-message). | whether this was the first time |

### Scenes

| Topic | Input | What it does | Returns |
|---|---|---|---|
| `scenes-get` | `profileId` | Reads the scenes with their modules, and all modules of the profile with their settings. | `scenes`, `profileModules` |
| `scenes-save` | `profileId`, `scenes` | Saves the full list of scenes of the profile. | `sceneIds` in the order of the input |
| `profile-module-add` | `profileId`, `moduleId`, `placement`, `values` | Adds an installed module to the profile. All required fields must be filled in. | `profileModuleId` |
| `profile-module-update` | `profileModuleId`, `placement`, `values` | Replaces the settings of the module. Required fields are checked again. | nothing |
| `profile-module-remove` | `profileModuleId` | Removes it from the profile and its scenes. Other profiles are not affected. | nothing |
| none | none | Reads the scenes and modules of all profiles for `scenes/config/set`. Modules that are not installed are left out. | `scenes`, `profileModules` |

How `scenes-save` works:

- A scene with a `sceneId` is updated and keeps its id. A scene with `sceneId` null is created.
- A scene of the profile that is missing from the input is deleted.
- The modules inside a scene are replaced as a whole. `scene_modules.id` is internal and never leaves the feature.
- Every `sceneId` and `profileModuleId` must belong to the given profile. Otherwise nothing is saved.
- Two scenes without times are refused.

### Catalog

| Topic | Input | What it does | Returns |
|---|---|---|---|
| `catalog-list` | `offset`, `limit`, `search`, `tag`, `installed` | One page of modules sorted by name, ignoring case. `search` looks in the name, both labels, both descriptions and tags. With `installed` true it returns only installed modules, including `custom` ones. Otherwise `custom` ones are left out. | `modules`, `total` |
| `catalog-get` | `moduleId` | Everything about one module. `usedBy` lists the profiles that have it. `sessionId` is its conversation in the AI workshop, or null. | the module, `sessionId`, `images`, `fields`, `usedBy` |
| `catalog-save` | `moduleName`, `label`, `description`, `sessionId`, `fields` | Writes a module from the AI workshop, see the rules above. | `moduleId` |
| `module-uninstall` | `moduleId`, `profileId` | Uninstalls it, see the rules above. | `moduleName` |
| none | list of folder names | Copies the report of the `modules` feature into the catalog. | whether anything changed |

- **Language:** the mirror has one language. Return `label` and `description` in it and fall back to the other language, then to `moduleName` for the label.
- **Images:** screenshots come first, then images from the internet. The list uses the first one as `image`.
- **Speed:** the catalog has about 1,400 modules. Do not run one query per module when listing.

### AI workshop

| Topic | Input | What it does | Returns |
|---|---|---|---|
| `ai-session-list` | none | Lists conversations without messages. | `sessions` |
| `ai-session-get` | `sessionId` | One conversation with its messages, oldest first. | `session` |
| `ai-session-create` | `name`, `description` | Creates a conversation with `status` `draft`. | `sessionId` |
| `ai-session-update` | `sessionId`, `status`, `claudeSessionId` | Changes only what was sent. | nothing |
| `ai-session-delete` | `sessionId` | Deletes it with its messages. The module stays in the catalog. | nothing |
| `ai-message-add` | `sessionId`, `role`, `text` | Adds a message. | nothing |

### Error codes

| Code | When |
|---|---|
| `invalidInput` | A value is missing, has a wrong type or is not allowed. |
| `notFound` | The id does not exist or belongs to another profile. |
| `nameTaken` | The profile or conversation name already exists. |
| `defaultProfile` | Somebody tried to delete the default profile. |
| `cameraOffline` | The photos of a profile cannot be deleted now. Used by the MQTT task. |
| `moduleNotInstalled` | Somebody tried to add a module that is not installed. |
| `moduleInUse` | The module cannot be uninstalled. Include `profileIds` of the other profiles that have it. |

## First start

On an empty database, `seed.py` does this in one transaction:

1. Creates the default profile, named `Výchozí`, with `isDefault` 1.
2. Adds the modules that ship with the project as `source` `custom`, with `installedAt` set. Take the list with its fields from `BUILTIN` in `backend/features/modules/catalog.py`.
3. Gives the default profile the `clock` module and a default scene, labelled `Celý den`, with the clock at `top_left`. The mirror is then not blank.

Step 2 also runs on every later start, so a change of the list in code reaches the database. It must keep the ids and must not touch anything people have set. Steps 1 and 3 run only when the database has no profiles, so they also skip a converted database.

## Converting the old database

`convert.py` reads the old file and creates the new one. It never writes to the old file, so going back means deleting the new one. It refuses to run when the new file already exists.

1. Copy the old file together with `-wal` and `-shm` into a temporary folder, and work with the copy. Stop the old features first.
2. Run `REINDEX` on the copy, then `PRAGMA integrity_check`. Stop if it does not say `ok`.
3. Create the new database without the seed and copy the data in one transaction.
4. Run `PRAGMA foreign_key_check` and `PRAGMA integrity_check` on the new file.
5. Compare the row counts and print them, without any contents.

**Step 2 matters.** The development database checked on 23 December 2026 has a damaged index on `module_fields`. A plain `COUNT(*)` returns 2,985, but the table holds 2,991 rows. Without the repair, six fields of `MMM-xiaomi` and `MMM-yandex-route` could be lost.

### Tables

| Old | New | Notes |
|---|---|---|
| `profiles` | `profiles` | Gets a numeric `id`, the default profile first. The name `default` becomes `Výchozí`. Everything that used the name now uses `profileId`. |
| `scene_instances` | `profile_modules` | The text id, for example `clock`, becomes a number. Remember the pairs for the next two rows. |
| `scene_windows` | `scenes` | `from_cron` and `to_cron` keep their values. `window_name` is dropped, but use it as the label when the label is empty. |
| `scene_window_entries` | `scene_modules` | `window_id` becomes `sceneId`, `instance_id` becomes `profileModuleId`. |
| `scene_default_entries` | `scenes` and `scene_modules` | For each profile that has rows here, create one scene labelled `Výchozí` without times and put the modules in it. A profile without rows here gets no default scene, not even the default profile. The mirror is then empty when no other scene applies, and that is fine. |
| `module_catalog` | `module_catalog` | Keep the ids. Set `installedAt` for every row whose `source` is not `community`, because the old table leaves it empty for `custom` modules. |
| `module_fields`, `module_tags`, `module_images`, `module_screenshots` | same names | Keep ids and values, only the column names change. |
| `ai_module_sessions` | `ai_module_sessions` | `scope` becomes `status`. |
| `ai_module_messages` | `ai_module_messages` | Only the column names change. |
| `*_config` | `*_config` | `monitor_config` becomes `display_config`. See below. |
| `camera_photos` | not copied | Photos belong to the camera. A later task renames the files. |
| `module_install_jobs` | not copied | Only a history of finished installs. |
| none | `messages` | New table, it starts empty. |

### Times

The old database stores times as `2026-12-23 17:30:00`, already in UTC. Write them as `2026-12-23T17:30:00Z`.

### Settings

Convert the key to `camelCase`. Skip a value that equals the default in code. These keys are special:

| Old key | What to do |
|---|---|
| `monitor_config.dim_timeout_s` | Move to `core_config.dimTimeoutS`. |
| `monitor_config.brightness_night`, `sleep_timeout_s`, `ddc_bus` | Drop. Nothing uses them. |
| `camera_config.recognition_timeout_s` | Drop. Nothing uses it. |

For shared devices take only the rows of the default profile and drop personal ones.

## SQL

This is the whole schema. It was run on SQLite and its columns, references and nullable columns match the tables above.

```sql
-- Technical
CREATE TABLE schema_migrations (
    version   INTEGER PRIMARY KEY,
    appliedAt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE module_install_jobs (
    id         TEXT PRIMARY KEY NOT NULL,
    moduleName TEXT NOT NULL,
    status     TEXT NOT NULL,
    phase      TEXT NOT NULL DEFAULT '',
    percent    INTEGER NOT NULL DEFAULT 0,
    startedAt  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    finishedAt TEXT,
    error      TEXT
);

-- Profiles
CREATE TABLE profiles (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL UNIQUE CHECK (name <> ''),
    isDefault INTEGER NOT NULL DEFAULT 0 CHECK (isDefault IN (0, 1)),
    createdAt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE UNIQUE INDEX idx_profiles_one_default ON profiles(isDefault) WHERE isDefault = 1;
CREATE TABLE messages (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    profileId    INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    text         TEXT NOT NULL CHECK (text <> ''),
    durationS    INTEGER NOT NULL CHECK (durationS > 0),
    createdAt    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    firstShownAt TEXT
);
CREATE INDEX idx_messages_profile ON messages(profileId);

-- Devices, shared by everyone
CREATE TABLE camera_config (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    key   TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL CHECK (json_valid(value))
);
CREATE TABLE radar_config (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    key   TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL CHECK (json_valid(value))
);
CREATE TABLE distance_config (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    key   TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL CHECK (json_valid(value))
);
CREATE TABLE mic_config (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    key   TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL CHECK (json_valid(value))
);
CREATE TABLE speaker_config (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    key   TEXT NOT NULL UNIQUE,
    value TEXT NOT NULL CHECK (json_valid(value))
);

-- Devices, per person
CREATE TABLE display_config (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    profileId INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    key       TEXT NOT NULL,
    value     TEXT NOT NULL CHECK (json_valid(value)),
    UNIQUE (profileId, key)
);
CREATE TABLE core_config (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    profileId INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    key       TEXT NOT NULL,
    value     TEXT NOT NULL CHECK (json_valid(value)),
    UNIQUE (profileId, key)
);

-- AI workshop
CREATE TABLE ai_module_sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    status          TEXT NOT NULL CHECK (status IN ('draft', 'installed')),
    name            TEXT NOT NULL UNIQUE,
    description     TEXT NOT NULL DEFAULT '',
    claudeSessionId TEXT,
    createdAt       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE ai_module_messages (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    sessionId INTEGER NOT NULL REFERENCES ai_module_sessions(id) ON DELETE CASCADE,
    role      TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'sys')),
    text      TEXT NOT NULL DEFAULT '',
    createdAt TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX idx_ai_module_messages_session ON ai_module_messages(sessionId);

-- Modules
CREATE TABLE module_catalog (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    moduleName        TEXT NOT NULL UNIQUE,
    labelCs           TEXT NOT NULL DEFAULT '',
    labelEn           TEXT NOT NULL DEFAULT '',
    descriptionCs     TEXT NOT NULL DEFAULT '',
    descriptionEn     TEXT NOT NULL DEFAULT '',
    category          TEXT NOT NULL DEFAULT '',
    source            TEXT NOT NULL CHECK (source IN ('custom', 'installed', 'community', 'ai')),
    repoUrl           TEXT NOT NULL DEFAULT '',
    maintainer        TEXT NOT NULL DEFAULT '',
    stars             INTEGER,
    installedAt       TEXT,
    aiModuleSessionId INTEGER REFERENCES ai_module_sessions(id) ON DELETE SET NULL
);
CREATE INDEX idx_module_catalog_ai_session ON module_catalog(aiModuleSessionId);
CREATE TABLE module_fields (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    moduleId    INTEGER NOT NULL REFERENCES module_catalog(id) ON DELETE CASCADE,
    key         TEXT NOT NULL,
    labelCs     TEXT NOT NULL DEFAULT '',
    labelEn     TEXT NOT NULL DEFAULT '',
    required    INTEGER NOT NULL DEFAULT 0 CHECK (required IN (0, 1)),
    fieldType   TEXT NOT NULL DEFAULT 'text',
    placeholder TEXT NOT NULL DEFAULT '',
    help        TEXT NOT NULL DEFAULT '',
    optionsJson TEXT CHECK (optionsJson IS NULL OR json_valid(optionsJson)),
    sort        INTEGER NOT NULL DEFAULT 0,
    UNIQUE (moduleId, key)
);
CREATE TABLE module_tags (
    moduleId INTEGER NOT NULL REFERENCES module_catalog(id) ON DELETE CASCADE,
    tag      TEXT NOT NULL,
    PRIMARY KEY (moduleId, tag)
);
CREATE INDEX idx_module_tags_tag ON module_tags(tag);
CREATE TABLE module_images (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    moduleId INTEGER NOT NULL REFERENCES module_catalog(id) ON DELETE CASCADE,
    url      TEXT NOT NULL,
    caption  TEXT NOT NULL DEFAULT '',
    sort     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_module_images_module ON module_images(moduleId);
CREATE TABLE module_screenshots (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    moduleId  INTEGER NOT NULL REFERENCES module_catalog(id) ON DELETE CASCADE,
    assetPath TEXT NOT NULL,
    caption   TEXT NOT NULL DEFAULT '',
    sort      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_module_screenshots_module ON module_screenshots(moduleId);

-- Scenes
CREATE TABLE profile_modules (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    profileId  INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    moduleId   INTEGER NOT NULL REFERENCES module_catalog(id) ON DELETE CASCADE,
    valuesJson TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(valuesJson)),
    placement  TEXT NOT NULL DEFAULT 'region' CHECK (placement IN ('region', 'overlay')),
    createdAt  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX idx_profile_modules_profile ON profile_modules(profileId);
CREATE INDEX idx_profile_modules_module ON profile_modules(moduleId);
CREATE TABLE scenes (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    profileId INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    label     TEXT NOT NULL DEFAULT '',
    fromCron  TEXT,
    toCron    TEXT,
    CHECK ((fromCron IS NULL) = (toCron IS NULL))
);
CREATE INDEX idx_scenes_profile ON scenes(profileId);
CREATE UNIQUE INDEX idx_scenes_one_default ON scenes(profileId) WHERE fromCron IS NULL;
CREATE TABLE scene_modules (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    sceneId         INTEGER NOT NULL REFERENCES scenes(id) ON DELETE CASCADE,
    profileModuleId INTEGER NOT NULL REFERENCES profile_modules(id) ON DELETE CASCADE,
    position        TEXT NOT NULL,
    sort            INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_scene_modules_scene ON scene_modules(sceneId);
CREATE INDEX idx_scene_modules_profile_module ON scene_modules(profileModuleId);
```

## Done when

- [ ] A new empty database starts, has 21 tables and contains the default profile, the shipped modules and one scene with a clock.
- [ ] Starting again changes nothing, and ids stay the same.
- [ ] Deleting a profile removes its settings, modules, scenes and messages, and nothing of anybody else. Its id is not used again.
- [ ] The default profile cannot be deleted, and there can never be two.
- [ ] A person without their own setting gets the value of the default profile, and without that the default in code.
- [ ] A reset of one profile does not change another.
- [ ] Saving scenes keeps the ids of existing scenes. When one scene in the input is wrong, nothing is saved.
- [ ] One person can have the same module twice with different settings.
- [ ] A scene cannot contain a module of another profile.
- [ ] A message that waited for days still has its full time when it is first shown.
- [ ] A second confirmation does not change `firstShownAt`, and a message that has run out is not active.
- [ ] Uninstalling a module that another profile has is refused, returns `moduleInUse` and changes nothing.
- [ ] A report from `modules` with an empty list deletes no settings and no scenes.
- [ ] Saving an edited store module keeps its name and `repoUrl`.
- [ ] Deleting a conversation removes its messages and keeps the module.
- [ ] The conversion of a copy of the real database passes both checks, keeps all catalog rows and leaves the old file unchanged.
- [ ] The old tests still pass, and the diff touches only `backend/features/data/` and `backend/shared/paths.py`.

Run the tests with `python3 -m pytest` in `backend/`. Every test must use its own temporary database, never the real one. The `sandbox` fixture in `backend/conftest.py` shows how.

## Open decisions

Do not decide these yourself. Build what is written above, and expect a change if the owner says otherwise.

- **`module_install_jobs`** stays, as a log of installs and their errors. It is not decided how it gets filled: no workflow sends the installs to `data` yet. Decide it before step 10. Until then create the table and leave it empty.
- **Uninstalling a `custom` module** is not decided. It would come back from the seed on the next start. Until then refuse it with `invalidInput`.
- **`speaker_config`**: it is not decided whether the volume is shared or personal. For now it is shared.
