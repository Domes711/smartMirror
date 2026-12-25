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
