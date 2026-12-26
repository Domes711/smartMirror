"""Rules of the `display` feature: when the monitor is on and what it shows.

Called by mqtt.py, calls the driver. Knows nothing about MQTT. All functions
must be called from one thread.
"""

import logging
import time

from features.display.constants import (
    DEFAULT_OFF_DELAY_S, POWER_ON, POWER_STANDBY, SETTINGS, STATE, VCP_POWER,
)

log = logging.getLogger(__name__)


class Display:
    def __init__(self, driver, send_state, call_soon, call_later):
        """send_state(payload) reports what is real. call_soon and call_later
        are those of Bus."""
        self._driver = driver
        self._send_state = send_state
        self._call_soon = call_soon
        self._call_later = call_later
        self._active = False
        self._present = False
        self._settings = {}
        self._countdown = None
        self._change_waits = False

    def start(self) -> None:
        """Really switch it off. After a crash the monitor may still be on,
        and the state must not say something else."""
        self._switch(False)

    # ----------------------------------------------------------------------- #
    # on and off
    # ----------------------------------------------------------------------- #
    def set_present(self, present: bool) -> None:
        """Somebody came or left. The same value again means nothing new, it
        comes after every restart of the broker."""
        if present == self._present:
            return
        self._present = present
        if present:
            self._stop_countdown()
            if not self._active:
                self._switch(True)
        elif self._active:
            self._start_countdown()

    def set_active(self, active: bool) -> None:
        """Switched by hand, from the app."""
        self._stop_countdown()
        if active != self._active:
            self._switch(active)
        if self._active and not self._present:
            self._start_countdown()

    def _start_countdown(self) -> None:
        self._stop_countdown()
        seconds = self._settings.get("offDelayS", DEFAULT_OFF_DELAY_S)
        log.info("nobody is here, switching off in %s s", seconds)
        self._countdown = self._call_later(seconds, self._countdown_ran_out)

    def _stop_countdown(self) -> None:
        if self._countdown:
            self._countdown.cancel()
            self._countdown = None

    def _countdown_ran_out(self) -> None:
        self._countdown = None
        self._switch(False)

    def _switch(self, active: bool) -> None:
        if self._driver.ddcutil_setvcp(VCP_POWER, POWER_ON if active else POWER_STANDBY):
            self._active = active
            if active:
                time.sleep(self._driver.POWER_ON_WAIT_S)
                self._driver.init_monitor()
                self._apply_settings()
        else:
            log.error("the monitor could not be switched %s", "on" if active else "off")
        self._report()

    # ----------------------------------------------------------------------- #
    # settings
    # ----------------------------------------------------------------------- #
    def set_settings(self, settings: dict) -> None:
        """Remember them, and use them now if the monitor is on."""
        changed = any(settings[key] != self._settings.get(key)
                      for key in SETTINGS if key in settings)
        self._settings = settings
        # The monitor is slow. While somebody moves a slider, only the last of
        # the settings that have already arrived is used.
        if self._active and changed and not self._change_waits:
            self._change_waits = True
            self._call_soon(self._use_changed_settings)

    def _use_changed_settings(self) -> None:
        if self._change_waits and self._active:
            self._apply_settings()
            self._report()
        self._change_waits = False

    def _apply_settings(self) -> None:
        """All of them: a changed preset or mode resets the others. A missing
        one is left as the monitor has it."""
        self._change_waits = False
        for key, (code, names) in SETTINGS.items():
            if key not in self._settings:
                continue
            value = self._settings[key]
            if names is not None and value not in names:
                log.warning("unknown value of %s, skipped", key)
                continue
            self._driver.ddcutil_setvcp(code, names[value] if names else str(value))

    # ----------------------------------------------------------------------- #
    # state
    # ----------------------------------------------------------------------- #
    def _report(self) -> None:
        """Values read from the monitor, not those it was asked for. One that
        cannot be read is left out."""
        state = {"active": self._active}
        if self._active:
            for name, code in STATE.items():
                value = self._driver.ddcutil_getvcp(code)
                if value is not None:
                    state[name] = value
        self._send_state(state)
