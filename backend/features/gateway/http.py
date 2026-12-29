"""The HTTP side of the gateway, the only thing the app can reach.

    GET  /api/live                  everything known, then every change (SSE)
    GET  /api/camera/stream         the live picture, only in dev mode
    GET  /api/photos/{photoId}      a photo
    GET  /api/ai/{sessionId}/files/{path}   the preview of a module
    POST /api/{feature}/{command}   send a command, get its result

There are no CORS headers on purpose, and a command has to be sent as JSON.
Another website open in the same browser can then neither read the live data
nor control the mirror.
"""

import http.client
import json
import logging
import os
import queue
from http.server import BaseHTTPRequestHandler
from urllib.parse import unquote, urlsplit

from features.gateway.constants import (
    DEFAULT_CAMERA_PORT, KEEP_ALIVE_S, MAX_SKIPPED_SIZE, SOCKET_TIMEOUT_S, STATUS_OF_ERROR,
)
from features.gateway.mqtt import GatewayMqtt
from features.gateway.service import is_dev_mode, max_body_of
from shared.bus import BusError
from shared.http import ThreadingHTTPServer

log = logging.getLogger(__name__)


def make_server(host: str, port: int, gateway: GatewayMqtt) -> ThreadingHTTPServer:
    class Handler(_Handler):
        pass
    Handler.gateway = gateway
    return ThreadingHTTPServer((host, port), Handler)


class _Handler(BaseHTTPRequestHandler):
    gateway: GatewayMqtt
    protocol_version = "HTTP/1.1"
    timeout = SOCKET_TIMEOUT_S

    def log_message(self, *_):      # every request would be too much
        pass

    def do_GET(self) -> None:  # noqa: N802
        parts = urlsplit(self.path).path.split("/")
        if parts[:3] == ["", "api", "ai"] and parts[4:5] == ["files"]:
            # Written by the agent, so it runs without access to this gateway.
            # For the browser it is then another website, also when it loads
            # its own files.
            self._file(lambda: self.gateway.module_file(parts[3], unquote("/".join(parts[5:]))),
                       {"Content-Security-Policy": "sandbox allow-scripts"})
            return
        if self._is_from_elsewhere():
            self._error("notFound")
            return
        match parts:
            case ["", "api", "live"]:
                self._live()
            case ["", "api", "camera", "stream"] if is_dev_mode():
                self._camera_stream()
            case ["", "api", "photos", photo_id]:
                self._file(lambda: self.gateway.photo(photo_id))
            case _:
                self._error("notFound")

    def do_POST(self) -> None:  # noqa: N802
        parts = urlsplit(self.path).path.split("/")
        if len(parts) != 4 or parts[:2] != ["", "api"]:
            self._refuse_body(404, "notFound")
            return
        feature, command = parts[2:]
        payload = self._read_body(max_body_of(feature, command))
        if payload is None:
            return
        try:
            result = self.gateway.send(feature, command, payload)
        except BusError as e:
            self._error(e.code, e.details)
        except Exception as e:  # noqa: BLE001
            # Without the text of the error, it may quote the payload.
            log.error("%s/%s: %s", feature, command, type(e).__name__)
            self._error("failed")
        else:
            self._json(202 if result is None else 200, result or {})

    # ----------------------------------------------------------------------- #
    # reading
    # ----------------------------------------------------------------------- #
    def _read_body(self, max_size: int) -> dict | None:
        """None when it was refused, the answer is already sent."""
        if self.headers.get_content_type() != "application/json":
            return self._refuse_body(415, "invalidInput")
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._refuse_body(411, "invalidInput")
        if not 0 <= size <= max_size:
            self._skip(size)
            return self._refuse_body(413, "invalidInput")
        try:
            payload = json.loads(self.rfile.read(size))
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            self._error("invalidInput")
            return None
        return payload

    def _skip(self, size: int) -> None:
        """Read a large body away. A browser that is still sending would see
        only a broken connection, not the reason."""
        left = size if size <= MAX_SKIPPED_SIZE else 0
        while left > 0 and (data := self.rfile.read(min(left, 65536))):
            left -= len(data)

    def _refuse_body(self, status: int, code: str) -> None:
        """The body was not read, so the connection cannot be used again."""
        self.close_connection = True
        self._json(status, {"error": code})

    # ----------------------------------------------------------------------- #
    # writing
    # ----------------------------------------------------------------------- #
    def _error(self, code: str, details: dict | None = None) -> None:
        self._json(STATUS_OF_ERROR.get(code, 500), {"error": code, **(details or {})})

    def _json(self, status: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _is_from_elsewhere(self) -> bool:
        """A picture can be shown by another website even without CORS."""
        return self.headers.get("Sec-Fetch-Site") == "cross-site"

    def _camera_stream(self) -> None:
        port = int(os.environ.get("CAMERA_PORT", DEFAULT_CAMERA_PORT))
        camera = http.client.HTTPConnection("127.0.0.1", port, timeout=SOCKET_TIMEOUT_S)
        try:
            camera.request("GET", "/stream.mjpg")
            response = camera.getresponse()
        except OSError:
            camera.close()
            self._error("cameraOffline")
            return
        self.close_connection = True
        self.send_response(response.status)
        self.send_header("Content-Type", response.headers["Content-Type"])
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            while data := response.read1(65536):
                self.wfile.write(data)
        except OSError:
            pass      # the app or the camera has gone
        finally:
            response.close()
            camera.close()

    def _file(self, load, headers: dict | None = None) -> None:
        try:
            kind, data = load()
        except BusError as e:
            self._error(e.code)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def _live(self) -> None:
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        live = self.gateway.live
        app = live.open()
        try:
            while True:
                try:
                    kind, data = app.get(timeout=KEEP_ALIVE_S)
                except queue.Empty:
                    self.wfile.write(b": nothing new\n\n")
                    continue
                if kind is None:
                    return
                text = json.dumps(data, ensure_ascii=False)
                self.wfile.write(f"event: {kind}\ndata: {text}\n\n".encode())
        except OSError:
            pass      # the app was closed
        finally:
            live.close(app)
