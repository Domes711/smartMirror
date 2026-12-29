"""First start of an empty database, and the modules shipped with the project.

run() is called on every start of the daemon. The default profile and its
scene are created only once, the list of shipped modules follows the code.
"""

from datetime import datetime, timezone

from features.data import db
from features.data.constants import TIME_FORMAT
from features.data.store import catalog, profile_modules, profiles, scenes

DEFAULT_PROFILE = "Výchozí"
DEFAULT_SCENE = "Celý den"


def _field(key: str, label: str, required: bool = True, field_type: str = "text",
           placeholder: str = "") -> dict:
    return {"key": key, "labelCs": label, "labelEn": "", "required": required,
            "fieldType": field_type, "placeholder": placeholder, "help": "",
            "options": None}


# Folder -> Czech name and the settings the app asks for.
SHIPPED = {
    "clock": ("Hodiny", []),
    "alert": ("Upozornění", []),
    "compliments": ("Komplimenty", []),
    "MMM-GoogleCalendar": ("Google kalendář", [
        _field("calendars[0].calendarID", "Calendar ID",
               placeholder="…@group.calendar.google.com")]),
    "newsfeed": ("Zprávy (RSS)", [
        _field("feeds[0].url", "RSS URL", placeholder="https://…/rss"),
        _field("feeds[0].title", "Název", required=False, placeholder="Zprávy")]),
    "MMM-Mail": ("E-mail", [
        _field("host", "IMAP host"),
        _field("user", "Uživatel"),
        _field("password", "Heslo")]),
    "MMM-Spending": ("Útraty", [
        _field("token", "Wallet API token")]),
    "MMM-HA-Reminders": ("Připomínky (HA)", [
        _field("haUrl", "HA URL"),
        _field("token", "HA token"),
        _field("entity", "todo entity")]),
    "MMM-Brno-Transit": ("MHD Brno", [
        _field("stopName", "Zastávka", field_type="brno_stop",
               placeholder="např. Hlavní nádraží")]),
    "MMM-Package-Tracker": ("Zásilky", [
        _field("apiKey", "AfterShip API key"),
        _field("entity", "HA todo (balíčky)")]),
    "weather": ("Počasí", [
        _field("apiKey", "OWM API key"),
        _field("lat", "Lat"),
        _field("lon", "Lon")]),
    "MMM-Assist-Status": ("Asistent – stav", []),
    "MMM-AI-Display": ("Asistent – odpověď", []),
}


def run() -> None:
    """Safe to repeat, a second run changes nothing."""
    with db.tx():
        is_new = not profiles.list_all()
        if is_new:
            profile_id = profiles.create(DEFAULT_PROFILE, is_default=True)
        for name, (label, fields) in SHIPPED.items():
            _write_shipped(name, label, fields)
        if is_new:
            _add_first_scene(profile_id)


def _write_shipped(name: str, label: str, fields: list[dict]) -> None:
    module = catalog.get_by_name(name)
    if module is None:
        module = catalog.get(catalog.create(name, "custom"))
    # Opened in the AI workshop: from then on people decide what it is called
    # and what can be set, not the list above.
    if module["aiModuleSessionId"] is not None:
        return
    installed_at = module["installedAt"] or datetime.now(
        timezone.utc).strftime(TIME_FORMAT)
    catalog.update(module["id"], source="custom", labelCs=label,
                   installedAt=installed_at)
    catalog.replace_fields(module["id"], fields)


def _add_first_scene(profile_id: int) -> None:
    clock = catalog.get_by_name("clock")["id"]
    added = profile_modules.add(profile_id, clock, "region", {})
    scene = scenes.create(profile_id, DEFAULT_SCENE, None, None)
    scenes.replace_modules(scene, [
        {"profileModuleId": added, "position": "top_left", "sort": 0}])
