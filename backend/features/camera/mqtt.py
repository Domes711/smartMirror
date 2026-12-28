"""Messages of the `camera` feature. No rules, those are in service.py."""

import base64
import binascii

from features.camera import photos
from features.camera.album import Album
from features.camera.constants import DEV_MODES
from features.camera.service import Camera
from shared import topics
from shared.bus import Bus, BusError
from shared.hardware import is_fake


class CameraMqtt:
    def __init__(self, bus: Bus, capture, photo_files: photos.Photos, faces_path: str):
        self.bus = bus
        self._capture = capture
        self.camera = Camera(capture, send_state=bus.state, send_event=bus.event,
                             call_later=bus.call_later)
        # The capture has its own thread, everything else is on that of the bus.
        capture.on_face = lambda profile_id: bus.call_soon(self.camera.face_seen, profile_id)
        capture.on_fingers = lambda count: bus.call_soon(self.camera.fingers_seen, count)
        capture.on_open = lambda: bus.call_soon(self.camera.report)
        bus.on_config(capture.set_settings)
        bus.on(topics.state("presence"), self._on_presence)
        bus.on_command("mode", self._on_mode)

        self.album = Album(photo_files, faces_path, send_state=bus.state,
                           run_aside=bus.run_aside, call_soon=bus.call_soon)

        def report(*_):
            self.album.report()
        bus.on_command("photo-put", self._on_photo_put, after=report)
        # Waits for a frame, so on its own thread.
        bus.on_command("photo-capture", self._on_photo_capture, own_thread=True,
                       after=lambda *_: bus.call_soon(report))
        bus.on_command("photo-get", self._on_photo_get)
        bus.on_command("photo-delete", self._on_photo_delete, after=report)
        bus.on_command("photos-delete", self._on_photos_delete)
        bus.on_command("train", lambda p: self.album.train(_profile(p)))
        if is_fake():
            bus.on_command("pretend", self._on_pretend)

    def start(self) -> None:
        self.camera.report()
        self.album.report()
        self.bus.start()
        self._capture.start()

    def stop(self) -> None:
        self._capture.stop()
        self.bus.stop()

    def _on_presence(self, _topic: str, payload: dict) -> None:
        self.camera.set_present(payload.get("present") is True)

    def _on_mode(self, payload: dict) -> None:
        mode = payload.get("mode")
        if mode is not None and mode not in DEV_MODES:
            raise BusError("invalidInput")
        self.camera.set_dev_mode(mode)

    # ----------------------------------------------------------------------- #
    # photos
    # ----------------------------------------------------------------------- #
    def _on_photo_put(self, payload: dict) -> dict:
        profile_id = _profile(payload)
        try:
            data = base64.b64decode(payload.get("data"), validate=True)
        except (TypeError, ValueError, binascii.Error):
            raise BusError("invalidInput") from None
        jpeg = photos.jpeg_from_upload(data) if data else None
        if jpeg is None:
            raise BusError("invalidInput")
        return {"photoId": self.album.add(profile_id, jpeg)}

    def _on_photo_capture(self, payload: dict) -> dict:
        profile_id = _profile(payload)
        frame = self._capture.take_photo()
        if frame is None:
            raise BusError("cameraOffline")
        jpeg = photos.jpeg_from_frame(frame)
        return {"photoId": self.bus.call_and_wait(lambda: self.album.add(profile_id, jpeg))}

    def _on_photo_get(self, payload: dict) -> dict:
        jpeg = self.album.read(payload.get("photoId"))
        if jpeg is None:
            raise BusError("notFound")
        return {"type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}

    def _on_photo_delete(self, payload: dict) -> None:
        if not self.album.delete(payload.get("photoId")):
            raise BusError("notFound")

    def _on_photos_delete(self, payload: dict) -> None:
        """The new list goes before the result, only then `data` deletes the
        profile."""
        self.album.delete_all(_profile(payload))
        self.album.report()

    def _on_pretend(self, payload: dict) -> None:
        """Fingers for a computer that cannot count them."""
        self.camera.fingers_seen(int(payload.get("fingers", 0)))


def _profile(payload: dict) -> int:
    profile_id = payload.get("profileId")
    if not isinstance(profile_id, int) or isinstance(profile_id, bool) or profile_id < 1:
        raise BusError("invalidInput")
    return profile_id
