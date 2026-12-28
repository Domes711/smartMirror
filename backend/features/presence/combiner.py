"""The decision whether somebody is at the mirror. No messages, no threads.

Both sensors have to agree. One alone sees ghosts and would wake the mirror
for nobody. A sensor that is offline, switched off or has not said anything
yet counts as nobody, so a broken one can never leave the mirror on.
"""

SENSORS = ("radar", "distance")


class PresenceCombiner:
    def __init__(self):
        self._online = dict.fromkeys(SENSORS, False)
        self._sees = dict.fromkeys(SENSORS, False)

    def set_online(self, sensor: str, online: bool) -> None:
        self._online[sensor] = online

    def set_state(self, sensor: str, active: bool, present: bool) -> None:
        self._sees[sensor] = active and present

    @property
    def is_present(self) -> bool:
        return all(self._online[s] and self._sees[s] for s in SENSORS)
