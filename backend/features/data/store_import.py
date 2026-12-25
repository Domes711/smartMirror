"""Import of the module store (github.com/Domes711/MMM-store) into the catalog.

The store has one folder per module:

    modules/<moduleName>/mm-store.json      name, description, tags, wizard
                                            (the settings) and screenshots
    modules/<moduleName>/screenshots/*.png

Addresses, authors and stars are not there, they come from the catalog of
MagicMirror. Without an address a module cannot be installed.

Modules that ship with the project, were built in the AI workshop or were
opened there are left alone. Store modules that are gone from the store are
removed, unless somebody has them.

Run by hand, never by the daemon:

    cd backend
    python3 -m features.data.store_import
    python3 -m features.data.store_import --src ~/MMM-store --no-upstream
"""

import argparse
import json
import logging
import os
import shutil
import subprocess
import urllib.request

from features.data import db, seed
from features.data.store import catalog
from shared import paths

log = logging.getLogger(__name__)

STORE_REPO = os.environ.get("MMM_STORE_REPO") or \
    "https://github.com/Domes711/MMM-store.git"
STORE_BRANCH = os.environ.get("MMM_STORE_BRANCH") or "main"
UPSTREAM_CATALOG = "https://modules.magicmirror.builders/data/modules.json"
UPSTREAM_IMAGES = "https://modules.magicmirror.builders/images/"


# --------------------------------------------------------------------------- #
# downloading
# --------------------------------------------------------------------------- #
def sync_repo(dest: str, repo: str, branch: str) -> None:
    """Clone the store, or move an existing copy to its current version."""
    def git(*args):
        subprocess.run(["git", *args], check=True)

    if os.path.isdir(os.path.join(dest, ".git")):
        git("-C", dest, "remote", "set-url", "origin", repo)
        git("-C", dest, "fetch", "--depth", "1", "origin", branch)
        git("-C", dest, "reset", "--hard", "FETCH_HEAD")
    else:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        git("clone", "--depth", "1", "--branch", branch, repo, dest)


def fetch_upstream(url: str = UPSTREAM_CATALOG) -> dict:
    """moduleName -> entry of the MagicMirror catalog."""
    request = urllib.request.Request(url, headers={"User-Agent": "smartmirror"})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.load(response)
    return best_by_name(data["modules"] if isinstance(data, dict) else data)


def best_by_name(entries: list[dict]) -> dict:
    """Several forks can share a name. One that is not archived wins, then
    the one with the most stars."""
    def rank(entry):
        return not entry.get("isArchived"), entry.get("stars") or 0

    best = {}
    for entry in entries:
        name = entry.get("name")
        if name and (name not in best or rank(entry) > rank(best[name])):
            best[name] = entry
    return best


# --------------------------------------------------------------------------- #
# mm-store.json -> columns
# --------------------------------------------------------------------------- #
def _text(value, language: str) -> str:
    """{"cs": …, "en": …} or a plain text. A missing language is replaced by
    the other one."""
    if isinstance(value, dict):
        other = "en" if language == "cs" else "cs"
        return str(value.get(language) or value.get(other) or "")
    return "" if value is None else str(value)


def _placeholder(item: dict) -> str:
    value = item.get("placeholder") or item.get("default")
    # A default that is a list or an object is shown as JSON. A placeholder
    # with an object is a text in two languages.
    if not item.get("placeholder") and isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return _text(value, "cs")


def _options(raw) -> list[dict] | None:
    """Plain values or {value, label} -> always {value, label} with texts."""
    options = []
    for item in raw or []:
        if not isinstance(item, dict):
            item = {"value": item}
        value = item.get("value")
        if value is None:
            continue
        options.append({
            "value": value if isinstance(value, str) else json.dumps(value),
            "label": _text(item.get("label"), "cs") or str(value)})
    return options or None


def fields_from_wizard(wizard) -> list[dict]:
    fields = {}
    for item in wizard or []:
        if not isinstance(item, dict) or not item.get("key"):
            continue
        key = str(item["key"])
        fields.setdefault(key, {
            "key": key,
            "labelCs": _text(item.get("label"), "cs"),
            "labelEn": _text(item.get("label"), "en"),
            "required": bool(item.get("required")),
            "fieldType": item.get("type") or "text",
            "placeholder": _placeholder(item),
            "help": _text(item.get("help"), "cs"),
            "options": _options(item.get("options"))})
    return list(fields.values())


def copy_screenshots(name: str, module_dir: str, relative_paths) -> list[str]:
    """Copy the pictures as `<name>.png`, `<name>-2.png`, … into the folder
    the store screen reads from. Returns the file names."""
    os.makedirs(paths.MODULE_ASSETS_DIR, exist_ok=True)
    names = []
    for relative in relative_paths or []:
        # Resolved, so that neither `..` nor a link leads out of the module.
        source = os.path.realpath(os.path.join(module_dir, relative))
        if not source.startswith(module_dir + os.sep) or not os.path.isfile(source):
            continue
        number = f"-{len(names) + 1}" if names else ""
        file_name = f"{name}{number}{os.path.splitext(source)[1] or '.png'}"
        shutil.copyfile(source, os.path.join(paths.MODULE_ASSETS_DIR, file_name))
        names.append(file_name)
    return names


# --------------------------------------------------------------------------- #
# import
# --------------------------------------------------------------------------- #
def import_store(store_dir: str, upstream: dict, keep_stale: bool = False) -> dict:
    """Write all modules of the store in one transaction. Returns counts."""
    modules_dir = os.path.realpath(os.path.join(store_dir, "modules"))
    counts = {"imported": 0, "skipped": 0, "invalid": 0,
              "withoutAddress": 0, "removed": 0}
    in_store = set()
    with db.tx():
        for name in sorted(os.listdir(modules_dir)):
            module_dir = os.path.join(modules_dir, name)
            meta_path = os.path.join(module_dir, "mm-store.json")
            if not os.path.isfile(meta_path):
                continue
            in_store.add(name)
            module = catalog.get_by_name(name)
            if module and (module["source"] in ("custom", "ai")
                           or module["aiModuleSessionId"] is not None):
                counts["skipped"] += 1
                continue
            try:
                with open(meta_path, encoding="utf-8") as f:
                    meta = json.load(f)
                if not isinstance(meta, dict):
                    raise ValueError("not an object")
            except (OSError, ValueError) as e:
                log.warning("skipping %s: %s", name, e)
                counts["invalid"] += 1
                continue
            module_id = module["id"] if module else catalog.create(name, "community")
            _write_module(module_id, name, module_dir, meta, upstream.get(name))
            counts["imported"] += 1
            if not catalog.get(module_id)["repoUrl"]:
                counts["withoutAddress"] += 1
        if not keep_stale:
            for module in catalog.unused_community():
                if module["moduleName"] not in in_store:
                    catalog.delete(module["id"])
                    counts["removed"] += 1
    return counts


def _write_module(module_id: int, name: str, module_dir: str, meta: dict,
                  upstream: dict | None) -> None:
    columns = {
        "labelCs": _text(meta.get("name"), "cs"),
        "labelEn": _text(meta.get("name"), "en"),
        "descriptionCs": _text(meta.get("description"), "cs"),
        "descriptionEn": _text(meta.get("description"), "en"),
    }
    # Without the MagicMirror catalog the values of the last import stay.
    if upstream is not None:
        columns |= {"category": upstream.get("category") or "",
                    "repoUrl": upstream.get("url") or "",
                    "maintainer": upstream.get("maintainer") or "",
                    "stars": upstream.get("stars")}
        image = upstream.get("image")
        catalog.replace_images(module_id, [UPSTREAM_IMAGES + image] if image else [])
    catalog.update(module_id, **columns)
    catalog.replace_fields(module_id, fields_from_wizard(meta.get("wizard")))
    catalog.replace_tags(module_id, [
        t for t in meta.get("tags") or [] if isinstance(t, str) and t])
    catalog.replace_screenshots(
        module_id, copy_screenshots(name, module_dir, meta.get("screenshots")))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--src", help="use this copy of the store, do not download it")
    parser.add_argument("--repo", default=STORE_REPO)
    parser.add_argument("--branch", default=STORE_BRANCH)
    parser.add_argument("--no-upstream", action="store_true",
                        help="do not download addresses, authors and stars")
    parser.add_argument("--keep-stale", action="store_true",
                        help="keep modules that are no longer in the store")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="[%(levelname)s] [store_import] %(message)s")

    source = args.src
    if not source:
        source = os.path.join(paths.VAR_DIR, "mmm-store")
        log.info("downloading the store into %s", source)
        sync_repo(source, args.repo, args.branch)
    upstream = {}
    if not args.no_upstream:
        try:
            upstream = fetch_upstream()
            log.info("catalog of MagicMirror: %d modules", len(upstream))
        except (OSError, ValueError, KeyError) as e:
            log.warning("catalog of MagicMirror is not available (%s), "
                        "addresses stay as they are", e)

    db.init()
    # The shipped modules have to be known first, some are in the store too.
    seed.run()
    counts = import_store(source, upstream, keep_stale=args.keep_stale)
    log.info("done: %s", ", ".join(f"{k}={v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
