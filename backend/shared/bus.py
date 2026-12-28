"""Messages between the features: settings, commands, answers and states.

Every feature talks to the others only through Bus. The rules it follows are
in docs/v1/implementation.md, Rules for every message.

    bus = Bus("radar")
    bus.on_config(apply_config)
    bus.on_command("active", set_active)
    bus.uses("data", "config-save")
    bus.state({"active": True, "present": False})
    bus.start()

Handlers run one after another on one thread of the feature, never on the
network thread. Messages carry passwords and photos, so only the topic and
the requestId may be logged.
"""

import json
import logging
import os
import queue
import threading
import traceback
import uuid
from collections import OrderedDict

from shared import topics
from shared.mqtt_client import MqttClient

log = logging.getLogger("bus")

REQUEST_TIMEOUT_S = 10
STOP_TIMEOUT_S = 2
REMEMBERED_RESULTS = 200
# Photos and recordings are not kept, 200 of them would not fit into memory.
REMEMBERED_RESULT_SIZE = 64 * 1024


class BusError(Exception):
    """A command that failed. Raised in a handler it becomes the error result,
    raised by request() it says why the other feature refused."""

    def __init__(self, code: str, **details):
        super().__init__(code)
        self.code = code
        self.details = details


def is_active(payload: dict) -> bool:
    """The value of `active` in a command that switches something."""
    if not isinstance(payload.get("active"), bool):
        raise BusError("invalidInput")
    return payload["active"]


class Timer:
    """Returned by Bus.call_later()."""
    clock: threading.Timer
    cancelled = False

    def cancel(self) -> None:
        self.cancelled = True
        self.clock.cancel()


class Bus:
    def __init__(self, feature: str, connection=None):
        """`connection` is replaced in tests, see shared/tests/fake_broker.py."""
        if feature not in topics.FEATURES and feature != topics.GATEWAY:
            raise ValueError(f"unknown feature: {feature}")
        self.feature = feature
        # The gateway does not say whether it runs, nobody asks for it.
        self._online_topic = (None if feature == topics.GATEWAY
                              else topics.online(feature))
        self._lost_handler = None
        self._lock = threading.RLock()
        self._handlers = []             # (topic pattern, function(topic, payload))
        self._commands = {}             # name -> (handler, own_thread, after)
        self._answers = set()           # topics of results this feature waits for
        self._retained = {}             # topic -> last text, sent on every connect
        self._results = OrderedDict()   # (command, requestId) -> text, None while running
        self._waiting = {}              # requestId -> (topic, Queue for the payload)
        self._started = False
        self._ready = False             # connected and subscribed
        self._queue = queue.Queue()
        self._unfinished = 0
        self._idle = threading.Condition(self._lock)
        self._worker = threading.Thread(target=self._work, daemon=True,
                                        name=f"bus-{feature}")
        self._connection = (connection or _Connection)(
            client_id=f"smartmirror-{feature}",
            last_will=(self._online_topic and (
                self._online_topic, _encode({"online": False}))),
            on_ready=self._on_ready, on_lost=self._on_lost,
            on_message=self._on_message)

    # ----------------------------------------------------------------------- #
    # what to listen to, only before start()
    # ----------------------------------------------------------------------- #
    def on_config(self, handler) -> None:
        """`handler(settings)` for every new settings of this feature."""
        self.on(topics.config(self.feature), lambda _topic, payload: handler(payload))

    def on_command(self, name: str, handler, own_thread: bool = False,
                   after=None) -> None:
        """`handler(payload)` returns a dict or None, or raises BusError.

        own_thread: for long work, and for a command that waits for another
        feature. The feature keeps answering in the meantime.
        after: `after(payload, result)` runs when the result is already sent.
        Not after an error and not for a repeated command.
        """
        self._check_not_started()
        topics.command(self.feature, name)   # raises when it does not exist
        self._commands[name] = (handler, own_thread, after)

    def on(self, pattern: str, handler) -> None:
        """`handler(topic, payload)` for topics of other features."""
        self._check_not_started()
        self._handlers.append((pattern, handler))

    def uses(self, feature: str, *names: str) -> None:
        """Commands of another feature that request() will be used for."""
        self._check_not_started()
        self._answers |= {topics.result(feature, name) for name in names}

    def on_lost(self, handler) -> None:
        """`handler()` when the broker disappeared. What it has said so far
        does not have to be true any more."""
        self._check_not_started()
        self._lost_handler = handler

    def subscriptions(self) -> set[str]:
        patterns = {pattern for pattern, _ in self._handlers} | self._answers
        if self._commands:
            patterns.add(topics.all_commands(self.feature))
        return patterns

    def _check_not_started(self) -> None:
        if self._started:
            raise RuntimeError("the bus has already started")

    # ----------------------------------------------------------------------- #
    # sending
    # ----------------------------------------------------------------------- #
    def state(self, payload: dict, name: str = "") -> None:
        """What is true now. Remembered and sent again on every connect."""
        self._send(topics.state(self.feature, name), payload)

    def config(self, feature: str, payload: dict) -> None:
        """Settings for another feature, only `data` sends them. Remembered
        like a state."""
        self._send(topics.config(feature), payload)

    def event(self, name: str, payload: dict) -> None:
        self._send(topics.event(self.feature, name), payload)

    def stream(self, payload: dict, name: str = "") -> None:
        self._send(topics.stream(self.feature, name), payload)

    def command(self, feature: str, name: str, payload: dict) -> None:
        """A command nobody waits for."""
        self._send(topics.command(feature, name), payload)

    def request(self, feature: str, name: str, payload: dict,
                timeout: float = REQUEST_TIMEOUT_S) -> dict:
        """Send a command and wait for its result. Raises BusError with the
        code of the other feature, `timeout`, or `offline` when the broker is
        not connected."""
        answer_topic = topics.result(feature, name)
        if answer_topic not in self._answers:
            raise RuntimeError(f"missing uses({feature!r}, {name!r})")
        request_id = uuid.uuid4().hex
        answer = queue.SimpleQueue()
        with self._lock:
            self._waiting[request_id] = (answer_topic, answer)
        try:
            if not self._send(topics.command(feature, name),
                              {"requestId": request_id, **payload}):
                raise BusError("offline")
            result = answer.get(timeout=timeout)
        except queue.Empty:
            log.warning("%s: no answer, requestId %s", answer_topic, request_id)
            raise BusError("timeout") from None
        finally:
            with self._lock:
                self._waiting.pop(request_id, None)
        details = {k: v for k, v in result.items()
                   if k not in ("requestId", "status", "error")}
        if result.get("status") != "done":
            raise BusError(str(result.get("error") or "failed"), **details)
        return details

    def _send(self, topic: str, payload: dict) -> bool:
        return self._send_text(topic, _encode(payload))

    def _send_text(self, topic: str, text: str) -> bool:
        """False when it was not sent. Only retained topics are sent later:
        an old command or event would do harm after an outage."""
        kind = topics.kind(topic)
        retain = kind in topics.RETAINED
        # The lock keeps the order: after a connect, _on_ready() must not send
        # an older state after a newer one.
        with self._lock:
            if retain:
                self._retained[topic] = text
            if not self._ready:
                return False
            self._connection.publish(topic, text, retain=retain,
                                     qos=0 if kind == "stream" else 1)
            return True

    # ----------------------------------------------------------------------- #
    # start and stop
    # ----------------------------------------------------------------------- #
    def start(self) -> None:
        """Does not wait for the broker, it can start later."""
        self._check_not_started()
        self._started = True
        self._worker.start()
        self._connection.start(sorted(self.subscriptions()))

    def stop(self) -> None:
        with self._lock:
            self._ready = False
        self._connection.stop()
        self._queue.put(None)
        if threading.current_thread() is not self._worker and self._worker.is_alive():
            self._worker.join(STOP_TIMEOUT_S)

    def _on_ready(self) -> None:
        """Subscribed, for the first time or after an outage."""
        with self._lock:
            self._ready = True
            if self._online_topic:
                self._connection.publish(self._online_topic, _encode({"online": True}),
                                         retain=True, qos=1)
            for topic, text in self._retained.items():
                self._connection.publish(topic, text, retain=True, qos=1)

    def _on_lost(self) -> None:
        with self._lock:
            self._ready = False
        if self._lost_handler:
            self.call_soon(self._lost_handler)

    # ----------------------------------------------------------------------- #
    # receiving, on the network thread
    # ----------------------------------------------------------------------- #
    def _on_message(self, topic: str, raw: bytes, retained: bool) -> None:
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            log.warning("%s: ignored, not a JSON object", topic)
            return
        match topics.kind(topic):
            case "result":
                self._take_answer(topic, payload)
            case "command" if retained:
                # It would run again after every start.
                log.warning("%s: ignored, a command must not be retained", topic)
            case "command":
                self._enqueue(lambda: self._run_command(topic, payload))
            case _:
                for pattern, handler in self._handlers:
                    if topics.matches(pattern, topic):
                        self._enqueue(lambda h=handler: self._guard(
                            topic, h, topic, payload))

    def _take_answer(self, topic: str, payload: dict) -> None:
        request_id = payload.get("requestId")
        with self._lock:
            waiting = (self._waiting.get(request_id)
                       if isinstance(request_id, str) else None)
        if waiting and waiting[0] == topic:
            waiting[1].put(payload)

    # ----------------------------------------------------------------------- #
    # handling, on the thread of the feature
    # ----------------------------------------------------------------------- #
    def call_soon(self, function, *args) -> None:
        """Run on the thread of the feature, after what is already waiting.
        For timers and for the start, so that they do not meet a handler."""
        self._enqueue(lambda: self._guard(
            f"{self.feature}.{getattr(function, '__name__', '?')}", function, *args))

    def call_and_wait(self, function):
        """Run on the thread of the feature and return the result, from a
        handler with own_thread that needs to be there for a moment."""
        if threading.current_thread() is self._worker:
            return function()
        answer = queue.SimpleQueue()

        def run():
            try:
                answer.put((function(), None))
            except Exception as e:  # noqa: BLE001
                answer.put((None, e))
        self.call_soon(run)
        result, error = answer.get()
        if error:
            raise error
        return result

    def run_aside(self, function) -> None:
        """Run on a new thread, for long work and for waiting."""
        name = getattr(function, "__name__", "?")
        self._begin()

        def run():
            try:
                self._guard(f"{self.feature}.{name}", function)
            finally:
                self._finish()
        threading.Thread(target=run, daemon=True, name=f"{self.feature}-{name}").start()

    def call_later(self, seconds: float, function) -> "Timer":
        """Like call_soon(), after some time. Cancel it from a handler and it
        will not run, even when the time has already passed."""
        timer = Timer()

        def run():
            if not timer.cancelled:
                function()
        run.__name__ = getattr(function, "__name__", "?")
        timer.clock = threading.Timer(seconds, self.call_soon, [run])
        timer.clock.daemon = True
        timer.clock.start()
        return timer

    def _enqueue(self, job) -> None:
        self._begin()
        self._queue.put(job)

    def _work(self) -> None:
        while (job := self._queue.get()) is not None:
            try:
                job()
            finally:
                self._finish()

    def _begin(self) -> None:
        with self._lock:
            self._unfinished += 1

    def _finish(self) -> None:
        with self._idle:
            self._unfinished -= 1
            self._idle.notify_all()

    def wait_idle(self, timeout: float) -> bool:
        """Wait until everything received is handled. For tests."""
        with self._idle:
            return self._idle.wait_for(lambda: self._unfinished == 0, timeout)

    def _run_command(self, topic: str, payload: dict) -> None:
        name = topic.rsplit("/", 1)[1]
        if name not in self._commands:
            log.warning("%s: ignored, unknown command", topic)
            return
        request_id = payload.pop("requestId", None)
        if request_id is not None and (
                not isinstance(request_id, str) or not request_id):
            log.warning("%s: ignored, requestId is not a text", topic)
            return
        if request_id and self._is_repeated(name, request_id):
            return
        handler, own_thread, after = self._commands[name]

        def run():
            self._answer(name, topic, handler, after, payload, request_id)

        run.__name__ = name
        if own_thread:
            self.run_aside(run)
        else:
            run()

    def _is_repeated(self, name: str, request_id: str) -> bool:
        """The broker may deliver a command twice. The second one gets the
        same result, or nothing while the first one is still running."""
        key = (name, request_id)
        with self._lock:
            if key not in self._results:
                self._results[key] = None
                while len(self._results) > REMEMBERED_RESULTS:
                    self._results.popitem(last=False)
                return False
            text = self._results[key]
        log.info("%s: repeated command, requestId %s", name, request_id)
        if text is not None:
            self._send_text(topics.result(self.feature, name), text)
        return True

    def _answer(self, name, topic, handler, after, payload, request_id) -> None:
        answer = {} if request_id is None else {"requestId": request_id}
        try:
            result = handler(payload) or {}
            text = _encode({**answer, "status": "done", **result})
            ok = True
        except BusError as e:
            log.info("%s: %s, requestId %s", topic, e.code, request_id)
            text = _encode({**answer, "status": "error", "error": e.code, **e.details})
            ok = False
        except Exception as e:  # noqa: BLE001
            _log_crash(topic, request_id, e)
            text = _encode({**answer, "status": "error", "error": "failed"})
            ok = False
        if request_id is not None:
            key = (name, request_id)
            with self._lock:
                if len(text) > REMEMBERED_RESULT_SIZE:
                    self._results.pop(key, None)
                elif key in self._results:
                    self._results[key] = text
            self._send_text(topics.result(self.feature, name), text)
        if ok and after:
            self._guard(topic, after, payload, result)

    def _guard(self, topic: str, function, *args) -> None:
        """An error in one message must not stop the feature."""
        try:
            function(*args)
        except Exception as e:  # noqa: BLE001
            _log_crash(topic, None, e)


def _encode(payload: dict) -> str:
    if not isinstance(payload, dict):
        raise TypeError("a message must be a dict")
    return json.dumps(payload, ensure_ascii=False, allow_nan=False)


def _log_crash(topic: str, request_id, error: Exception) -> None:
    """Without the text of the error, it often quotes the payload."""
    log.error("%s: %s, requestId %s\n%s", topic, type(error).__name__, request_id,
              "".join(traceback.format_tb(error.__traceback__)))


class _Connection(MqttClient):
    """The real broker. Reconnecting is done by MqttClient."""

    def __init__(self, client_id, last_will, on_ready, on_lost, on_message):
        super().__init__(client_id)
        self._last_will = last_will
        self._ready_callback = on_ready
        self._lost_callback = on_lost
        self._message_callback = on_message
        self._patterns = []
        self._subscribe_id = None
        if os.environ.get("MQTT_USERNAME"):
            self._client.username_pw_set(os.environ["MQTT_USERNAME"],
                                         os.environ.get("MQTT_PASSWORD"))
        if last_will:
            self._client.will_set(*last_will, qos=1, retain=True)
        self._client.on_subscribe = self._on_subscribe
        # No limit, so that everything unconfirmed is sent again at once
        # after an outage, see _on_connect().
        self._client.max_inflight_messages_set(0)

    def start(self, patterns: list[str]) -> None:
        self._patterns = patterns
        super().start()

    def stop(self) -> None:
        """The broker does not send the last will after a normal disconnect."""
        if self.connected and self._last_will:
            info = self.publish(*self._last_will, retain=True)
            try:
                info.wait_for_publish(STOP_TIMEOUT_S)
            except (AttributeError, RuntimeError, ValueError):
                pass   # the connection was lost meanwhile, the will was sent
        super().stop()

    def _on_connect(self, client, userdata, flags, rc) -> None:
        super()._on_connect(client, userdata, flags, rc)
        if rc != 0:
            return
        # Not ready yet. When this function ends, paho sends again everything
        # that was not confirmed before the outage. States sent from here
        # would be replaced by the old ones, so they wait for the answer to
        # the subscription, which always comes later.
        if self._patterns:
            _, self._subscribe_id = client.subscribe([(p, 1) for p in self._patterns])
        else:
            self._ready_callback()

    def _on_subscribe(self, _client, _userdata, message_id, granted) -> None:
        if message_id != self._subscribe_id:
            return
        if any(qos == 128 for qos in granted):
            log.error("%s: the broker refused a subscription", self.client_id)
        self._ready_callback()

    def _on_disconnect(self, client, userdata, rc) -> None:
        super()._on_disconnect(client, userdata, rc)
        self._lost_callback()

    def _on_message(self, _client, _userdata, message) -> None:
        self._message_callback(message.topic, message.payload, bool(message.retain))
