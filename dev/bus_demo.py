"""Two test programs for shared/bus.py that talk to each other.

    dev/v1.sh run python dev/bus_demo.py data      answers commands
    dev/v1.sh run python dev/bus_demo.py radar     asks every 10 seconds

They only pretend to be these features. Nothing is saved anywhere.
"""

import logging
import signal
import sys
import threading

from shared.bus import Bus, BusError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")

INTERVAL_S = 10


def run_data(stop: threading.Event) -> Bus:
    bus = Bus("data")
    done = 0

    def config_save(payload: dict) -> dict:
        nonlocal done
        done += 1
        print(f"command number {done} done", flush=True)
        return {}

    bus.on_command("config-save", config_save)
    bus.state({"profiles": []}, name="profiles")
    bus.start()
    return bus


def run_radar(stop: threading.Event) -> Bus:
    bus = Bus("radar")
    bus.uses("data", "config-save")
    bus.state({"active": True, "present": False})
    bus.start()

    def ask():
        while not stop.wait(INTERVAL_S):
            try:
                bus.request("data", "config-save",
                            {"device": "radar", "values": {"xOffset": 120}})
                print("data answered: done", flush=True)
            except BusError as e:
                print(f"no success: {e.code}", flush=True)
    threading.Thread(target=ask, daemon=True).start()
    return bus


def main() -> int:
    programs = {"data": run_data, "radar": run_radar}
    if len(sys.argv) != 2 or sys.argv[1] not in programs:
        print(__doc__)
        return 1
    stop = threading.Event()
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: stop.set())
    bus = programs[sys.argv[1]](stop)
    stop.wait()
    bus.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
