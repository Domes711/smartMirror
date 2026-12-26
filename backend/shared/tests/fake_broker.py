"""A broker in memory for tests of Bus and of the features.

    broker = FakeBroker()
    bus = Bus("radar", connection=broker.connection)

It keeps retained messages, understands `+`, and can crash a feature or
restart itself. Like the real one it delivers on its own thread, so call
settle() before looking at what happened.
"""

import json
import queue
import threading
import time
from typing import NamedTuple

from shared import topics


class Message(NamedTuple):
    topic: str
    payload: dict
    retain: bool
    qos: int
    sender: str | None    # the feature, None for the test itself


class FakeBroker:
    def __init__(self):
        self.sent = []           # every Message, in order
        self.retained = {}       # topic -> text
        self._running = True
        self._clients = []
        self._jobs = queue.Queue()
        self._errors = []
        threading.Thread(target=self._work, daemon=True).start()

    def connection(self, **callbacks):
        """Pass it to Bus instead of the real connection."""
        client = _FakeConnection(self, **callbacks)
        self._clients.append(client)
        return client

    # ---- what a test does --------------------------------------------------- #
    def publish(self, topic: str, payload, retain: bool | None = None) -> None:
        """Send as somebody who has no Bus. A text is sent as it is."""
        text = payload if isinstance(payload, str) else json.dumps(payload)
        if retain is None:
            retain = topics.kind(topic) in topics.RETAINED
        self.run(lambda: self._deliver(None, topic, text, retain, 1))

    def crash(self, feature: str) -> None:
        """The process died, so the broker sends its last will."""
        def crash():
            for client in self._clients:
                if client.connected and client.bus.feature == feature:
                    self._disconnect(client)
                    if client.last_will:
                        self._deliver(feature, *client.last_will, True, 1)
        self.run(crash)

    def shut_down(self) -> None:
        def shut_down():
            self._running = False
            self.retained.clear()
            for client in self._clients:
                self._disconnect(client)
        self.run(shut_down)

    def start_again(self) -> None:
        def start_again():
            self._running = True
            for client in self._clients:
                self._connect(client)
        self.run(start_again)

    def settle(self, timeout: float = 5) -> None:
        """Wait until every message has been handled, including those sent
        while handling."""
        deadline = time.monotonic() + timeout
        before = -1
        while before != len(self.sent):
            before = len(self.sent)
            for _ in range(2):   # what the features sent, and what that caused
                delivered = threading.Event()
                self.run(delivered.set)
                assert delivered.wait(max(0, deadline - time.monotonic())), \
                    "the broker is stuck"
                for client in self._clients:
                    assert client.bus.wait_idle(
                        max(0, deadline - time.monotonic())), \
                        f"{client.bus.feature} has not finished"
        if self._errors:
            raise self._errors[0]

    def topics(self) -> list[str]:
        return [m.topic for m in self.sent]

    def payloads(self, topic: str) -> list[dict]:
        return [m.payload for m in self.sent if m.topic == topic]

    # ---- inside, on the thread of the broker --------------------------------- #
    def run(self, job) -> None:
        self._jobs.put(job)

    def _work(self) -> None:
        while True:
            try:
                self._jobs.get()()
            except Exception as e:  # noqa: BLE001
                self._errors.append(e)

    def _connect(self, client) -> None:
        if not self._running or not client.started or client.connected:
            return
        client.connected = True
        for topic, text in list(self.retained.items()):
            if client.wants(topic):
                client.on_message(topic, text.encode(), True)
        client.on_ready()

    def _disconnect(self, client) -> None:
        if client.connected:
            client.connected = False
            client.on_lost()

    def _deliver(self, sender: str | None, topic: str, text: str, retain: bool,
                 qos: int) -> None:
        if not self._running:
            return
        try:
            payload = json.loads(text)
        except ValueError:
            payload = text
        self.sent.append(Message(topic, payload, retain, qos, sender))
        if retain:
            self.retained[topic] = text
        for client in self._clients:
            if client.connected and client.wants(topic):
                client.on_message(topic, text.encode(), False)


class _FakeConnection:
    """The same interface as shared.bus._Connection."""

    def __init__(self, broker, client_id, last_will, on_ready, on_lost, on_message):
        self.broker = broker
        self.last_will = last_will
        self.on_ready, self.on_lost, self.on_message = on_ready, on_lost, on_message
        self.bus = on_ready.__self__
        self.patterns = []
        self.started = self.connected = False

    def wants(self, topic):
        return any(topics.matches(p, topic) for p in self.patterns)

    def start(self, patterns):
        self.patterns = patterns
        self.started = True
        self.broker.run(lambda: self.broker._connect(self))

    def publish(self, topic, text, retain, qos):
        def publish():
            if self.connected:
                self.broker._deliver(self.bus.feature, topic, text, retain, qos)
        self.broker.run(publish)

    def stop(self):
        def stop():
            if self.connected and self.last_will:
                self.broker._deliver(self.bus.feature, *self.last_will, True, 1)
            self.started = self.connected = False
        self.broker.run(stop)
