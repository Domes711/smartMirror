"""The HC-SR04 sensor on GPIO. The only place that measures."""

import logging
import time

from features.distance.constants import (
    ECHO_TIMEOUT_S, GPIO_ECHO, GPIO_TRIG, SAMPLE_INTERVAL_S,
    SPEED_OF_SOUND_CM_PER_S, TRIGGER_PULSE_S,
)

log = logging.getLogger(__name__)


class Sonar:
    def __init__(self):
        import RPi.GPIO as GPIO      # only on the mirror
        self._gpio = GPIO
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)
        GPIO.setup(GPIO_TRIG, GPIO.OUT, initial=GPIO.LOW)
        GPIO.setup(GPIO_ECHO, GPIO.IN)
        log.info("measuring on GPIO %d and %d", GPIO_TRIG, GPIO_ECHO)

    def read_cm(self) -> float | None:
        """One measurement, None when nothing reflected the signal."""
        time.sleep(SAMPLE_INTERVAL_S)
        self._gpio.output(GPIO_TRIG, True)
        time.sleep(TRIGGER_PULSE_S)
        self._gpio.output(GPIO_TRIG, False)
        if not self._wait_while(0):
            return None
        start = time.monotonic()
        if not self._wait_while(1):
            return None
        return cm_from_echo(time.monotonic() - start)

    def _wait_while(self, value: int) -> bool:
        deadline = time.monotonic() + ECHO_TIMEOUT_S
        while self._gpio.input(GPIO_ECHO) == value:
            if time.monotonic() > deadline:
                return False
        return True


def cm_from_echo(seconds: float) -> float:
    """The sound goes there and back, so only half of the way counts."""
    return seconds * SPEED_OF_SOUND_CM_PER_S / 2
