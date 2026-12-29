"""Messages of the `data` feature.

Receives commands, calls service.py and sends the results. Knows who is at the
mirror and sends every feature its settings. The database is used only on the
one thread of the bus, so it has only one writer.
"""

import logging
import threading
import time

from features.data import defaults, service
from features.data.constants import START_WAIT_S
from shared import topics
from shared.bus import Bus, BusError

log = logging.getLogger(__name__)

SHARED = tuple(d for d in defaults.SETTINGS if d not in defaults.PER_PROFILE)


class DataMqtt:
    def __init__(self, bus: Bus):
        self.bus = bus
        self._at_mirror = None          # profileId from core/state, None is nobody
        self._mode = None               # mode from core/state
        self._monitor_on = False
        self._camera_online = False
        self._started = False           # the first settings were sent
        self._layout_version = None     # of the last scenes/config/set
        self._on_screen = set()         # messageIds sent to the person who is there
        self._core_known = threading.Event()
        self._modules_known = threading.Event()

        bus.on(topics.state("core"), self._on_core_state)
        bus.on(topics.state("display"), self._on_display_state)
        bus.on(topics.online("camera"), self._on_camera_online)
        bus.on(topics.state("modules"), self._on_modules_state)
        bus.on(topics.pattern("modules", "state", "install/+"), self._on_install_state)
        bus.uses("camera", "photos-delete")
        bus.uses("core", "message")
        self._register_commands()

    # ----------------------------------------------------------------------- #
    # commands
    # ----------------------------------------------------------------------- #
    def _register_commands(self) -> None:
        s, add = service, self._command
        scenes_changed = self._after(self._send_scenes, self._changed("scenes"))
        messages_changed = self._after(self._changed("messages"), self._show_messages)
        ai_changed = self._after(self._changed("ai"))

        add("config-get", lambda p: {"values": s.config_get(
            p.get("device"), p.get("profileId"))})
        add("config-save", lambda p: s.config_save(
            p.get("device"), p.get("values"), p.get("profileId")),
            after=self._send_changed_settings)
        add("config-reset", lambda p: s.config_reset(
            p.get("device"), p.get("profileId")),
            after=self._send_changed_settings)

        add("profile-create", lambda p: {"profileId": s.profile_create(p.get("name"))},
            after=self._after(self._send_profiles))
        add("profile-update", lambda p: s.profile_update(p.get("profileId"), p.get("name")),
            after=self._after(self._send_profiles))
        add("profile-delete", self._delete_profile, own_thread=True,
            after=lambda *_: self.bus.call_soon(self._send_scenes))

        add("message-add", lambda p: {"messageId": s.message_add(
            p.get("profileId"), p.get("text"), p.get("durationS"))},
            after=messages_changed)
        add("message-list", lambda p: {"messages": s.message_list(p.get("profileId"))})
        add("message-delete", lambda p: s.message_delete(p.get("messageId")),
            after=self._after_message_delete)

        add("scenes-get", lambda p: s.scenes_get(p.get("profileId")))
        add("scenes-save", lambda p: {"sceneIds": s.scenes_save(
            p.get("profileId"), p.get("scenes"))}, after=scenes_changed)
        add("profile-module-add", lambda p: {"profileModuleId": s.profile_module_add(
            p.get("profileId"), p.get("moduleId"), p.get("placement"), p.get("values"))},
            # Nothing for the mirror, it is not in any scene yet.
            after=self._after(self._changed("scenes")))
        add("profile-module-update", lambda p: s.profile_module_update(
            p.get("profileModuleId"), p.get("placement"), p.get("values")),
            after=scenes_changed)
        add("profile-module-remove", lambda p: s.profile_module_remove(
            p.get("profileModuleId")), after=scenes_changed)

        add("catalog-list", lambda p: s.catalog_list(
            p.get("offset"), p.get("limit"), p.get("search", ""), p.get("tag", ""),
            p.get("installed", False)))
        add("catalog-get", lambda p: s.catalog_get(p.get("moduleId")))
        add("catalog-save", lambda p: {"moduleId": s.catalog_save(
            p.get("moduleName"), p.get("label"), p.get("description"),
            p.get("sessionId"), p.get("fields"))}, after=self._after_catalog_save)
        add("module-uninstall", self._uninstall_module, after=self._after_uninstall)

        add("ai-session-list", lambda _p: {"sessions": s.ai_session_list()})
        add("ai-session-get", lambda p: {"session": s.ai_session_get(p.get("sessionId"))})
        add("ai-session-create", lambda p: {"sessionId": s.ai_session_create(
            p.get("name"), p.get("description"), p.get("moduleId"))}, after=ai_changed)
        add("ai-session-update", lambda p: s.ai_session_update(
            p.get("sessionId"), p.get("status"), p.get("claudeSessionId")),
            after=ai_changed)
        add("ai-session-delete", lambda p: s.ai_session_delete(p.get("sessionId")),
            after=ai_changed)
        # No event: the answer of the agent ends with ai-session-update.
        add("ai-message-add", lambda p: s.ai_message_add(
            p.get("sessionId"), p.get("role"), p.get("text")))

    def _command(self, name: str, handler, **options) -> None:
        def run(payload: dict):
            try:
                return handler(payload)
            except service.DataError as e:
                raise BusError(e.code, **e.details) from None
        self.bus.on_command(name, run, **options)

    @staticmethod
    def _after(*steps):
        def run(_payload: dict, _result: dict) -> None:
            for step in steps:
                step()
        return run

    def _changed(self, what: str):
        return lambda: self.bus.event("changed", {"what": what})

    # ----------------------------------------------------------------------- #
    # start
    # ----------------------------------------------------------------------- #
    def start(self) -> None:
        """The database must be ready, `online` promises that it works."""
        self._send_profiles()
        self.bus.start()
        deadline = time.monotonic() + START_WAIT_S
        for known in (self._core_known, self._modules_known):
            known.wait(max(0, deadline - time.monotonic()))
        self.bus.call_soon(self._send_everything)

    def _send_everything(self) -> None:
        for device in (*defaults.PER_PROFILE, *SHARED):
            self._send_settings(device)
        self._send_scenes()
        self._started = True

    # ----------------------------------------------------------------------- #
    # what the others say
    # ----------------------------------------------------------------------- #
    def _on_core_state(self, _topic: str, payload: dict) -> None:
        profile_id = payload.get("profileId")
        changed = profile_id != self._at_mirror
        self._at_mirror, self._mode = profile_id, payload.get("mode")
        self._core_known.set()
        if changed:
            self._on_screen.clear()
            # Before the first sending there is nothing to correct.
            if self._started:
                for device in defaults.PER_PROFILE:
                    self._send_settings(device)
        self._show_messages()

    def _on_display_state(self, _topic: str, payload: dict) -> None:
        self._monitor_on = payload.get("active") is True
        self._show_messages()

    def _on_camera_online(self, _topic: str, payload: dict) -> None:
        self._camera_online = payload.get("online") is True

    def _on_modules_state(self, _topic: str, payload: dict) -> None:
        changed = service.modules_on_disk(payload.get("installed"))
        self._modules_known.set()
        if changed and self._started:
            self._send_scenes()
            self._changed("catalog")()

    def _on_install_state(self, topic: str, payload: dict) -> None:
        service.install_report(topic.rsplit("/", 1)[1], payload.get("status"),
                               payload.get("error"))

    # ----------------------------------------------------------------------- #
    # settings and profiles
    # ----------------------------------------------------------------------- #
    def _shown_profile(self) -> int:
        """Whose settings apply. The default profile when nobody is there, or
        when core shows somebody who does not exist any more."""
        profiles = service.profile_list()
        if any(p["profileId"] == self._at_mirror for p in profiles):
            return self._at_mirror
        return self._default_profile(profiles)

    @staticmethod
    def _default_profile(profiles: list[dict]) -> int:
        return next(p["profileId"] for p in profiles if p["isDefault"])

    def _send_profiles(self) -> None:
        self.bus.state({"profiles": service.profile_list()}, name="profiles")

    def _send_settings(self, device: str) -> None:
        if device in defaults.PER_PROFILE:
            profile_id = self._shown_profile()
            payload = {"profileId": profile_id,
                       **service.config_get(device, profile_id)}
        else:
            payload = service.config_get(device)
        self.bus.config(device, payload)

    def _send_changed_settings(self, payload: dict, _result: dict) -> None:
        device, profile_id = payload["device"], payload.get("profileId")
        if device in defaults.PER_PROFILE:
            # A change of the default profile matters to everybody who has not
            # set the value.
            default = self._default_profile(service.profile_list())
            if profile_id not in (self._shown_profile(), default):
                return
        self._send_settings(device)

    def _delete_profile(self, payload: dict) -> None:
        """First the photos, then the database. Waits for the camera, so it
        runs on its own thread and returns for everything else."""
        profile_id = payload.get("profileId")
        self.bus.call_and_wait(lambda: service.profile_check_delete(profile_id))
        if not self._camera_online:
            raise BusError("cameraOffline")
        try:
            self.bus.request("camera", "photos-delete", {"profileId": profile_id})
        except BusError as e:
            if e.code in ("offline", "timeout"):
                raise BusError("cameraOffline") from None
            raise

        def delete():
            service.profile_delete(profile_id)
            self._send_profiles()
        self.bus.call_and_wait(delete)

    # ----------------------------------------------------------------------- #
    # scenes and modules
    # ----------------------------------------------------------------------- #
    def _send_scenes(self) -> None:
        """The whole layout, when it is different from the last one. Contains
        passwords of modules."""
        layout = service.scenes_for_mirror()
        version = service.layout_version(layout)
        if version != self._layout_version:
            self._layout_version = version
            self.bus.config("scenes", {"layoutVersion": version, **layout})

    def _after_catalog_save(self, payload: dict, _result: dict) -> None:
        # Only a conversation was connected, nothing to see in the store.
        if set(payload) <= {"moduleName", "sessionId"}:
            return
        self._send_scenes()
        self._changed("catalog")()

    def _uninstall_module(self, payload: dict) -> dict:
        name = service.module_uninstall(payload.get("moduleId"), payload.get("profileId"))
        # Before the result: the mirror has to stop using the module before
        # its folder is deleted.
        self._send_scenes()
        return {"moduleName": name}

    def _after_uninstall(self, payload: dict, _result: dict) -> None:
        """A store module changes only when its folder is gone, modules/state
        says that. One that cannot be downloaded again has left the catalog
        already."""
        try:
            service.catalog_get(payload["moduleId"])
        except service.DataError:
            self._changed("catalog")()

    # ----------------------------------------------------------------------- #
    # messages for people
    # ----------------------------------------------------------------------- #
    def _show_messages(self) -> None:
        """Send what waits for the person at the mirror, each message once
        during their stay."""
        if self._mode != "user" or not self._monitor_on or self._at_mirror is None:
            return
        waiting = [m for m in service.message_active(self._at_mirror)
                   if m["messageId"] not in self._on_screen]
        if not waiting:
            return
        self._on_screen |= {m["messageId"] for m in waiting}

        def show_waiting():
            for message in waiting:
                try:
                    self.bus.request("core", "message", message)
                except BusError as e:
                    log.info("message %d not shown: %s", message["messageId"], e.code)
                    self.bus.call_soon(self._on_screen.discard, message["messageId"])
                else:
                    self.bus.call_soon(self._message_shown, message["messageId"])
        self.bus.run_aside(show_waiting)

    def _message_shown(self, message_id: int) -> None:
        if service.message_shown(message_id):
            self._changed("messages")()

    def _after_message_delete(self, payload: dict, _result: dict) -> None:
        if payload["messageId"] in self._on_screen:
            self._on_screen.discard(payload["messageId"])
            self.bus.command("core", "message-hide", {"messageId": payload["messageId"]})
        self._changed("messages")()
