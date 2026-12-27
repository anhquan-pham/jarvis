"""PC volume: used by chat/voice commands and by the three-finger gesture. Windows only.

Each press of a Windows volume key changes the volume by 2%.
"""
import os

from .errors import ToolError

MUTE, DOWN, UP = 0xAD, 0xAE, 0xAF

GRACE = 0.3   # seconds a lost detection is forgiven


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


SLIDE_HOLD = 0.3   # seconds three fingers are held before moving counts
SLIDE_STEP = 0.03  # of the picture height for each 2%


class FingerSlider:
    """Three raised fingers moved up or down, like a slider."""

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.since = self.start = None
        self.seen = 0.0
        self.level = 0

    def update(self, y: float | None, now: float) -> tuple[bool, int]:
        """y: hand height while three fingers are up, else None. Returns (in use, steps)."""
        if y is None:
            if self.since is not None and now - self.seen <= GRACE:
                return True, 0
            self.reset()
            return False, 0
        self.seen = now
        if self.since is None:
            self.since = now
        if now - self.since < SLIDE_HOLD:
            return True, 0
        if self.start is None:
            self.start = y
            return True, 0
        moved = self.start - y  # up is positive
        steps = 0
        while moved >= (self.level + 1) * SLIDE_STEP:
            self.level += 1
            steps += 1
        while moved <= (self.level - 1) * SLIDE_STEP:
            self.level -= 1
            steps -= 1
        return True, steps
