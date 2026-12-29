"""Fixed values of the `ai_modules` feature. No logic. Topics are in
shared/topics.py."""

import os
import re

MODEL = os.environ.get("MODULE_AI_MODEL") or "claude-opus-4-8"
WORKSHOP_TOOLS = "Read,Write,Edit,Glob,Grep,WebFetch,WebSearch"
# People write passwords into the setup chat, so nothing there can send them
# to the internet.
SETUP_TOOLS = "Read,Glob,Grep"
AGENT_TIMEOUT_S = 20 * 60

MODULE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
CHAT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
# Abandoned setup chats are forgotten, the oldest first.
MAX_SETUP_CHATS = 20

# Settings the app asks for. Goes into the catalog, not to the mirror.
FIELDS_FILE = "fields.json"
# What the mirror does not need.
NOT_PUBLISHED = (FIELDS_FILE, "node_modules", ".git", ".claude")
# In the folder with modules. Hidden, so the mirror and the feature `modules`
# skip them.
NEW_VERSION, OLD_VERSION = ".updating-", ".replaced-"

MAX_FILE_SIZE = 10 * 1024 * 1024
