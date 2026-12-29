"""Fixed values of the `modules` feature. No logic. Topics are in
shared/topics.py."""

import re

# The name is the name of the folder. Not only MMM-*, the store has others too.
MODULE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")
# Addresses come from the catalog. Nothing else is downloaded.
REPO_URL = re.compile(r"https://(github|gitlab)\.com/[\w.-]+(/[\w.-]+)+/?", re.ASCII)

# Folders in modules/ that are not modules.
NOT_MODULES = ("default", "node_modules")
# Being installed or deleted. The mirror and the list skip hidden folders.
INSTALLING, REMOVING = ".installing-", ".removing-"

# Folders are changed also by the AI workshop and by hand.
WATCH_S = 10

README_NAMES = ("README.md", "readme.md", "Readme.md")
MAX_README_SIZE = 1024 * 1024
# Shorter than the gateway waits, so an empty text arrives and not an error.
README_TIMEOUT_S = 3

ASSET_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]*\.(png|jpg|jpeg|gif|webp)")
ASSET_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
               "gif": "image/gif", "webp": "image/webp"}
