"""Messages of the `data` feature.

Receives commands, calls service.py and sends the results. Knows who is at the
mirror and sends every feature its settings. Everything runs on the one thread
of the bus, so the database has only one writer.
"""

import logging
import threading

from features.data import defaults, service
from features.data.constants import START_WAIT_S
from shared import topics
from shared.bus import Bus, BusError

log = logging.getLogger(__name__)


class DataMqtt:
    def __init__(self, bus: Bus):
        self.bus = bus
        self._at_mirror = None      # profileId from core/state, None is nobody
        self._settings_sent = False
        self._core_known = threading.Event()

        bus.on(topics.state("core"), self._on_core_state)
        self._command("config-save", lambda p: service.config_save(
            p.get("device"), p.get("values"), p.get("profileId")),
            after=self._send_changed_settings)
        self._command("config-reset", lambda p: service.config_reset(
            p.get("device"), p.get("profileId")),
            after=self._send_changed_settings)
        self._command("profile-create", lambda p: {
            "profileId": service.profile_create(p.get("name"))},
            after=self._send_profiles)
        self._command("profile-update", lambda p: service.profile_update(
            p.get("profileId"), p.get("name")),
            after=self._send_profiles)

    def _command(self, name: str, handler, after=None) -> None:
        def run(payload: dict):
            try:
                return handler(payload)
            except service.DataError as e:
                raise BusError(e.code, **e.details) from None
        self.bus.on_command(name, run, after=after)

    # ----------------------------------------------------------------------- #
    # start
    # ----------------------------------------------------------------------- #
    def start(self) -> None:
        """The database must be ready, `online` promises that it works."""
        self._send_profiles()
        self.bus.start()
        self._core_known.wait(START_WAIT_S)
        self.bus.call_soon(self._send_all_settings)

    # ----------------------------------------------------------------------- #
    # who is at the mirror
    # ----------------------------------------------------------------------- #
    def _on_core_state(self, _topic: str, payload: dict) -> None:
        profile_id = payload.get("profileId")
        changed = profile_id != self._at_mirror
        self._at_mirror = profile_id
        self._core_known.set()
        # Before the first sending there is nothing to correct.
        if changed and self._settings_sent:
            self._send_personal_settings()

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

    # ----------------------------------------------------------------------- #
    # sending
    # ----------------------------------------------------------------------- #
    def _send_profiles(self, *_) -> None:
        self.bus.state({"profiles": service.profile_list()}, name="profiles")

    def _send_all_settings(self) -> None:
        for device in defaults.SETTINGS:
            self._send_settings(device)
        self._settings_sent = True

    def _send_personal_settings(self) -> None:
        for device in defaults.PER_PROFILE:
            self._send_settings(device)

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
