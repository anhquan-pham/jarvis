"""PC volume: used by chat/voice commands and by the claw gesture. Windows only.

Each press of a Windows volume key changes the volume by 2%.
"""
import math
import os

from .errors import ToolError

MUTE, DOWN, UP = 0xAD, 0xAE, 0xAF

HOLD = 0.5    # seconds the claw is held before it activates
GRACE = 0.3   # seconds a lost detection is forgiven
STEP = 15.0   # degrees of turn for each 2%
ASPECT = 4 / 3  # camera picture is 640x480


def _press(key: int, times: int = 1) -> None:
    if os.name != "nt":
        raise ToolError("Volume control works on Windows only.")
    import ctypes

    for _ in range(times):
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)  # key down
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)  # key up


def press_steps(steps: int) -> None:
    """Positive is louder, negative is quieter. One step is 2%."""
    if steps:
        _press(UP if steps > 0 else DOWN, abs(steps))


def control(action: str, amount: str = "") -> str:
    """The tool behind commands like 'volume up' or 'set volume to 30'."""
    action = action.strip().lower()
    if action == "mute":
        _press(MUTE)
        return "Switched mute on or off."
    if action not in ("up", "down", "set"):
        raise ToolError("action must be up, down, set or mute.")
    text = amount.strip().rstrip("%").strip()
    if not text and action != "set":
        text = "10"
    if not (text.isascii() and text.isdigit()) or int(text) > 100:
        raise ToolError("amount must be a number from 0 to 100.")
    steps = (int(text) + 1) // 2
    if action == "set":
        _press(DOWN, 50)  # go to zero first, so the result is exact
        press_steps(steps)
        return f"Volume set to {steps * 2}%."
    press_steps(steps if action == "up" else -steps)
    return f"Volume turned {action} by {steps * 2}%."


def _distance(a, b) -> float:
    return math.hypot((a.x - b.x) * ASPECT, a.y - b.y,
                      (getattr(a, "z", 0.0) - getattr(b, "z", 0.0)) * ASPECT)


def _joint_angle(a, b, c) -> float:
    """Angle at b in degrees: 180 is a straight finger."""
    ab, cb, ac = _distance(a, b), _distance(c, b), _distance(a, c)
    if not ab or not cb:
        return 180.0
    cos = (ab * ab + cb * cb - ac * ac) / (2 * ab * cb)
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))


def is_claw(lms) -> bool:
    """All five fingers out, with the four fingers partly bent."""
    wrist = lms[0]
    for mcp, pip, tip in ((5, 6, 8), (9, 10, 12), (13, 14, 16), (17, 18, 20)):
        if not 80 <= _joint_angle(lms[mcp], lms[pip], lms[tip]) <= 155:
            return False  # straight (open hand) or curled right up (fist)
        if _distance(lms[tip], wrist) <= _distance(lms[mcp], wrist):
            return False
    return _distance(lms[4], lms[5]) > 0.5 * _distance(wrist, lms[9])


def hand_angle(lms) -> float:
    """0 is upright; positive means turned right in the mirrored picture."""
    return math.degrees(math.atan2((lms[9].x - lms[0].x) * ASPECT, lms[0].y - lms[9].y))


class ClawKnob:
    """Turns a held claw into volume steps, like a knob."""

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.since = self.start = None
        self.seen = 0.0
        self.level = 0

    def update(self, hands: list, now: float) -> tuple[bool, int]:
        """Return (claw in use, volume steps to press now)."""
        if not (len(hands) == 1 and is_claw(hands[0])):
            if self.since is not None and now - self.seen <= GRACE:
                return True, 0
            self.reset()
            return False, 0
        self.seen = now
        if self.since is None:
            self.since = now
        if now - self.since < HOLD:
            return True, 0
        angle = hand_angle(hands[0])
        if self.start is None:
            self.start = angle
            return True, 0
        turned = (angle - self.start + 180) % 360 - 180
        steps = 0
        while turned >= (self.level + 1) * STEP:
            self.level += 1
            steps += 1
        while turned <= (self.level - 1) * STEP:
            self.level -= 1
            steps -= 1
        return True, steps
