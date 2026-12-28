"""Rules of the `speaker` feature: it keeps the volume that was set. What it
plays is not decided yet.

Called by mqtt.py, calls the driver. Knows nothing about MQTT.
"""

from features.speaker.constants import DEFAULTS


class Speaker:
    def __init__(self, driver, send_state):
        self._driver = driver
        self._send_state = send_state
        self._settings = dict(DEFAULTS)

    def report(self) -> None:
        """The volume the card really has. Without one the speaker does not
        work."""
        volume = self._driver.get_volume(self._settings["device"])
        self._send_state({"active": False} if volume is None
                         else {"active": True, "volume": volume})

    def set_settings(self, settings: dict) -> None:
        self._settings = {**DEFAULTS, **settings}
        self._driver.set_volume(self._settings["device"], self._settings["volume"])
        self.report()
