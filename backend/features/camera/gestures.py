"""Counting raised fingers with the `mediapipe` library."""

import logging

from features.camera.constants import HAND_CONFIDENCE, STEADY_FINGERS

log = logging.getLogger(__name__)


class HandDetector:
    def __init__(self):
        self._hands = None
        self.is_available = True

    def prepare(self) -> None:
        import mediapipe        # not on every computer
        # The version for Macs comes without this part.
        if not hasattr(mediapipe, "solutions"):
            log.warning("this mediapipe cannot count fingers, gestures are off")
            self.is_available = False
            return
        self._hands = mediapipe.solutions.hands.Hands(
            static_image_mode=False, max_num_hands=1,
            min_detection_confidence=HAND_CONFIDENCE,
            min_tracking_confidence=HAND_CONFIDENCE)

    def count(self, frame) -> int:
        """Raised fingers in the picture (RGB), 0 also without a hand."""
        if self._hands is None and self.is_available:
            self.prepare()
        if not self.is_available:
            return 0
        found = self._hands.process(frame)
        if not found.multi_hand_landmarks:
            return 0
        return count_fingers(found.multi_hand_landmarks[0], found.multi_handedness[0])


class SteadyCount:
    """Passes on a number only when it stays the same for a while."""

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._last = self._passed = 0
        self._times = 0

    def update(self, count: int) -> int | None:
        """The new number of fingers, None while nothing has changed."""
        self._times = self._times + 1 if count == self._last else 1
        self._last = count
        if self._times < STEADY_FINGERS or count == self._passed:
            return None
        self._passed = count
        return count


def count_fingers(hand_landmarks, handedness) -> int:
    """Count extended fingers from MediaPipe hand landmarks.

    Returns number of extended fingers (0-5).

    MediaPipe hand landmarks:
    - 0: WRIST
    - 1-4: THUMB (CMC, MCP, IP, TIP)
    - 5-8: INDEX (MCP, PIP, DIP, TIP)
    - 9-12: MIDDLE (MCP, PIP, DIP, TIP)
    - 13-16: RING (MCP, PIP, DIP, TIP)
    - 17-20: PINKY (MCP, PIP, DIP, TIP)
    """
    landmarks = hand_landmarks.landmark

    # Finger tip and pip landmark indices
    # Format: (tip_id, pip_id) for each finger
    finger_tips = [
        (4, 2),   # Thumb (TIP, IP) - special case
        (8, 6),   # Index (TIP, PIP)
        (12, 10), # Middle (TIP, PIP)
        (16, 14), # Ring (TIP, PIP)
        (20, 18), # Pinky (TIP, PIP)
    ]

    count = 0

    # Check thumb separately (horizontal comparison for left/right hand)
    thumb_tip = landmarks[4]
    thumb_ip = landmarks[2]

    # Determine if it's left or right hand
    is_right_hand = handedness.classification[0].label == "Right"

    # Thumb is extended if tip is further from wrist than IP joint
    # For right hand: tip.x > ip.x, for left hand: tip.x < ip.x
    if is_right_hand:
        if thumb_tip.x < thumb_ip.x:  # Note: MediaPipe mirrors horizontally
            count += 1
    else:
        if thumb_tip.x > thumb_ip.x:
            count += 1

    # Check other four fingers (vertical comparison)
    for tip_id, pip_id in finger_tips[1:]:
        tip = landmarks[tip_id]
        pip = landmarks[pip_id]

        # Finger is extended if tip is above (lower y value) than PIP joint
        if tip.y < pip.y:
            count += 1

    return count
