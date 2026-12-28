"""The live picture, the only thing of the camera that does not go through the
broker. Only for this computer, the app gets it through the gateway.

    GET /stream.mjpg
"""

from http.server import BaseHTTPRequestHandler

from features.camera.picture import Picture
from shared.http import ThreadingHTTPServer


def make_server(host: str, port: int, picture: Picture) -> ThreadingHTTPServer:
    class Handler(_Handler):
        pass
    Handler.picture = picture
    return ThreadingHTTPServer((host, port), Handler)


class _Handler(BaseHTTPRequestHandler):
    picture: Picture

    def log_message(self, *_):
        pass

    def do_GET(self) -> None:  # noqa: N802
        if self.path != "/stream.mjpg":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=FRAME")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        pictures = self.picture.watch()
        try:
            for jpeg in pictures:
                if jpeg is None:
                    # Nothing to send, but this is how a closed app is noticed.
                    self.wfile.write(b"\r\n")
                    continue
                self.wfile.write(b"--FRAME\r\nContent-Type: image/jpeg\r\n"
                                 b"Content-Length: %d\r\n\r\n%b\r\n" % (len(jpeg), jpeg))
        except OSError:
            pass
        finally:
            pictures.close()
