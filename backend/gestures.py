"""Hand gestures from the camera. Runs only while the camera is on, and never sends video anywhere."""
import math
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

from .config import ROOT
from .errors import ToolError
from .volume import FingerSlider, press_steps

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")
MODEL_PATH = ROOT / "data" / "hand_landmarker.task"
# The 21 hand points are joined in this order when drawing.
CONNECTIONS = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11),
               (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]


def ensure_model(path: Path = MODEL_PATH) -> Path:
    """The hand model (about 8 MB) is downloaded once, the first time the camera starts."""
    if path.is_file() and path.stat().st_size > 1_000_000:
        return path
    try:
        path.parent.mkdir(exist_ok=True)
        temp = path.with_suffix(".part")
        with urllib.request.urlopen(MODEL_URL, timeout=30) as response, open(temp, "wb") as out:
            out.write(response.read())
        temp.replace(path)
    except OSError:
        raise ToolError(f"The hand model could not be downloaded. Save {MODEL_URL} as {path} and try again.") from None
    return path

CLOSE_TAB_HOLD = 1.0  # seconds
PLAY_HOLD = 1.0  # seconds
CLOSE_TAB_GRACE = 0.3  # a lost detection this short does not count as letting go
TIPS = {4: "Thumb", 8: "Index", 12: "Middle", 16: "Ring", 20: "Pinky"}


def _up(lms, tip, pip):
    return lms[tip].y < lms[pip].y


def _thumb_out(lms):
    return abs(lms[4].x - lms[17].x) > abs(lms[2].x - lms[17].x) + 0.04


def all_five_up(lms) -> bool:
    return _thumb_out(lms) and all(_up(lms, t, p) for t, p in ((8, 6), (12, 10), (16, 14), (20, 18)))


def two_down(lms) -> bool:
    """Index and middle fingers pointing down, ring and pinky curled."""
    def reach(i):
        return math.hypot((lms[i].x - lms[0].x) * 4 / 3, lms[i].y - lms[0].y)

    pointing = all(lms[tip].y - lms[mcp].y > abs(lms[tip].x - lms[mcp].x) * 4 / 3
                   and reach(tip) > reach(tip - 2) for tip, mcp in ((8, 5), (12, 9)))
    return pointing and all(reach(tip) < reach(tip - 2) for tip in (16, 20))


def thumbs_up(lms) -> bool:
    """Thumb pointing up above a closed fist. A sideways thumb is the YouTube skip gesture."""
    def reach(i, j=0):
        return math.hypot((lms[i].x - lms[j].x) * 4 / 3, lms[i].y - lms[j].y)

    rise = lms[2].y - lms[4].y
    return (rise > 1.5 * abs(lms[4].x - lms[2].x) * 4 / 3
            and lms[5].y - lms[4].y > 0.3 * reach(9)  # well above the first knuckle
            and all(reach(tip) < reach(tip - 2) for tip in (8, 12, 16, 20)))


def three_up(lms) -> bool:
    """Index, middle and ring raised, pinky down. The thumb does not matter."""
    return all(_up(lms, t, p) for t, p in ((8, 6), (12, 10), (16, 14))) and not _up(lms, 20, 18)


SWIPE_DISTANCE = 0.2  # of the picture width the open hand must travel
SWIPE_TIME = 0.5      # seconds it has to do it in
SWIPE_READY = 0.2     # the hand is seen open this long first, so entering the picture is not a swipe
SWIPE_GRACE = 0.3     # a lost detection this short does not count as letting go


class Swipe:
    """One open hand moved sideways, up or down. After it fires, the hand has to close or leave before the next."""

    def __init__(self):
        self.seen = float("-inf")
        self.reset()

    def reset(self) -> None:
        self.since = None
        self.path = []  # (time, x, y) of the middle knuckle
        self.done = False

    def update(self, point, now: float) -> str | None:
        """point: the middle knuckle while one open hand is up, else None. Returns "left", "right", "up" or "down"."""
        if point is None:
            if now - self.seen > SWIPE_GRACE:
                self.reset()
            return None
        if now - self.seen > SWIPE_GRACE:
            self.reset()
        self.seen = now
        if self.since is None:
            self.since = now
        if self.done or now - self.since < SWIPE_READY:
            return None
        self.path = [p for p in self.path if now - p[0] <= SWIPE_TIME] + [(now, point.x, point.y)]
        for _, x, y in self.path:
            dx, dy = point.x - x, (point.y - y) * 3 / 4
            if abs(dx) >= SWIPE_DISTANCE and abs(dy) < abs(dx) / 2:
                self.done, self.path = True, []
                return "right" if dx > 0 else "left"  # the picture is mirrored, like the user sees it
            if abs(dy) >= SWIPE_DISTANCE and abs(dx) < abs(dy) / 2:
                self.done, self.path = True, []
                return "down" if dy > 0 else "up"  # y grows downwards in the picture
        return None


CLAP_APART = 2.0  # hand lengths between the palms before the hands count as apart
CLAP_TOUCH = 1.0  # hand lengths between the palms that count as together
CLAP_TIME = 0.7   # seconds to get from apart to together
PINCH_CLOSE = 0.25  # hand lengths between thumb and index tips to grab
PINCH_OPEN = 0.45   # and to let go; wider, so a shaky hand does not drop
PINCH_HOLD = 0.25   # seconds before the mouse button goes down
PINCH_GRACE = 0.2   # a lost pinch this short does not drop
SWITCH_HOLD = 0.5   # seconds of horns before the window switcher opens
SWITCH_STEP = 0.08  # of the picture width the hand moves for each window
SWITCH_GONE = 0.4   # the hand is out of the picture this long to choose
SWITCH_LIMIT = 15.0 # seconds; Alt is never held longer than this
DIAMOND_PULL = 1.0  # hand lengths the palms must move apart from the diamond
DIAMOND_TIME = 1.5  # seconds to do it after the diamond was last seen


def _clap_gap(hands) -> float | None:
    """Sideways distance between two palms in hand lengths, or None if they are not level."""
    def centre(lms):
        points = [lms[i] for i in (0, 5, 9, 13, 17)]
        return sum(p.x for p in points) / 5 * 4 / 3, sum(p.y for p in points) / 5

    # Wrist to middle knuckle stays visible even when the palm is seen from the side.
    size = max(sum(math.hypot((h[9].x - h[0].x) * 4 / 3, h[9].y - h[0].y) for h in hands) / 2, 0.001)
    (x1, y1), (x2, y2) = centre(hands[0]), centre(hands[1])
    return abs(x1 - x2) / size if abs(y1 - y2) <= size else None


def _dist(a, b) -> float:
    return math.hypot((a.x - b.x) * 4 / 3, a.y - b.y)


def _palms(hands) -> tuple[float, float]:
    """Distance between the two palms, and the hand length to measure it with."""
    first, second = hands
    return _dist(first[9], second[9]), max((_dist(first[9], first[0]) + _dist(second[9], second[0])) / 2, 0.001)


def diamond(hands) -> bool:
    """Both index tips touching, both thumb tips touching below them, the hands themselves apart."""
    first, second = hands
    gap, size = _palms(hands)
    return (_dist(first[8], second[8]) < 0.5 * size and _dist(first[4], second[4]) < 0.5 * size
            and (first[4].y + second[4].y - first[8].y - second[8].y) / 2 > 0.6 * size
            and gap > CLAP_TOUCH * size
            and all(_up(h, t, p) for h in hands for t, p in ((12, 10), (16, 14), (20, 18))))


def pinch(lms, limit: float = PINCH_CLOSE) -> bool:
    """Thumb and index tips touching, held out from the palm (in a fist they are curled in)."""
    return (_dist(lms[4], lms[8]) < limit * _dist(lms[9], lms[0])
            and _dist(lms[8], lms[0]) > 1.2 * _dist(lms[5], lms[0]))


def horns(lms) -> bool:
    """Index and pinky up, middle and ring down. The thumb does not matter."""
    return (_up(lms, 8, 6) and _up(lms, 20, 18)
            and not (_up(lms, 12, 10) or _up(lms, 16, 14)))


def fist(lms) -> bool:
    return not any(_up(lms, t, p) for t, p in ((8, 6), (12, 10), (16, 14), (20, 18)))


def youtube_fullscreen(press, user32=None) -> None:
    """Press F, but only with YouTube in front, so nothing else gets a stray letter."""
    import ctypes

    if user32 is None:
        if os.name != "nt":
            return
        user32 = ctypes.windll.user32
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(ctypes.c_void_p(user32.GetForegroundWindow()), title, 512)
    if "youtube" in title.value.lower():
        press("f")


def _window_command(command: int, user32=None) -> None:
    """Send a title bar button command to the window in front (Windows only).

    Win+Down is not used: on a maximized window it only restores it the first time.
    """
    import ctypes
    from ctypes import wintypes

    if user32 is None:
        if os.name != "nt":
            return
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    window = user32.GetForegroundWindow()
    if not window:
        return
    name = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(window, name, 256)
    if name.value in ("Progman", "WorkerW", "Shell_TrayWnd"):  # the desktop and taskbar stay
        return
    user32.PostMessageW(window, 0x0112, command, 0)  # WM_SYSCOMMAND


def minimize_window(user32=None) -> None:
    _window_command(0xF020, user32)  # SC_MINIMIZE


def maximize_window(user32=None) -> None:
    _window_command(0xF030, user32)  # SC_MAXIMIZE


def move_window(direction: str, user32=None) -> None:
    """Send the window in front to the monitor on the left or right: Win+Shift+arrow (Windows only).

    Sent directly because pyautogui's arrow keys lose Shift when Num Lock is on.
    """
    if user32 is None:
        if os.name != "nt":
            return
        import ctypes
        user32 = ctypes.windll.user32
    arrow = {"left": 0x25, "right": 0x27}[direction]
    keys = ((0x5B, 1), (0xA0, 0), (arrow, 1))  # left Win, left Shift, arrow; 1 marks an extended key
    for key, extended in keys:
        user32.keybd_event(key, 0, extended, 0)
    for key, extended in reversed(keys):
        user32.keybd_event(key, 0, extended | 2, 0)  # 2: key up


def gesture_name(hands) -> str:
    """The gesture being held up now, for the camera preview. Same order as GestureEngine.update."""
    if not hands:
        return "No hand"
    if len(hands) == 2:
        if diamond(hands):
            return "Diamond: Pull Apart for Full Screen"
        return "Two Hands: Clap to Close Window"
    lms = hands[0]
    if pinch(lms):
        return "Pinch: Click and Drag"
    if horns(lms):
        return "Horns: Switch Window"
    if len(hands) == 1 and two_down(lms):
        return "Two Fingers Down: Close Tab"
    if len(hands) == 1 and three_up(lms):
        return "Three Fingers: Volume"
    if all_five_up(lms):
        return "Open Hand: Swipe to Control Window"
    if thumbs_up(lms):
        return "Thumbs Up: Play / Pause"
    index, middle, ring, pinky = (_up(lms, t, p) for t, p in ((8, 6), (12, 10), (16, 14), (20, 18)))
    thumb = _thumb_out(lms)
    if index and not (middle or ring or pinky):
        return "Point: Move Cursor"
    if index and middle and not (ring or pinky):
        return "Two Fingers: Scroll"
    if not (index or middle or ring or pinky):
        if not thumb:
            return "Fist: Click"
        dx = lms[4].x - lms[2].x
        if abs(dx) > 0.035:
            return "Thumb Right: +5s" if dx > 0 else "Thumb Left: -5s"
    return "No gesture"


class GestureEngine:
    """Turns hand landmarks into mouse and keyboard actions. No camera code in here."""

    def __init__(self, actions, screen: tuple[int, int], smoothening: int = 3):
        self.actions, self.screen, self.smoothening = actions, screen, smoothening
        self.prev_y = None
        self.cursor = (0.0, 0.0)
        self.active = None
        self.started = 0.0
        self.last_action = float("-inf")
        self.slider = FingerSlider()
        self.swipe = Swipe()
        self.played = False  # one play/pause per thumbs up
        self.thumb_seen = float("-inf")
        self.two_hands_at = float("-inf")
        self.tab_closed = False  # one close per gesture: let go before the next
        self.down_seen = float("-inf")
        self.apart_at = float("-inf")  # when the two hands were last apart
        self.diamond_at, self.diamond_gap = float("-inf"), 0.0
        self.horns_since = self.switch_at = None
        self.switch_seen, self.switch_x, self.switch_fist = 0.0, 0.0, False
        self.pinch_since = None
        self.pinch_seen = float("-inf")
        self.dragging = False
        self.grip = (0.0, 0.0)  # where the hand was on the last drag frame

    def _hold(self, name, now, hold=0.7, cooldown=1.5) -> bool:
        if self.active != name:
            self.active, self.started = name, now
            return False
        if now - self.started >= hold and now - self.last_action >= cooldown:
            self.last_action = self.started = now
            return True
        return False

    def _switch(self, hands, now) -> tuple[bool, str | None]:
        """Alt + Tab with one hand. Returns (the switcher owns this frame, text to show)."""
        hand = hands[0] if len(hands) == 1 else None
        if self.switch_at is None:
            if self.switch_fist:  # the fist that chose a window must not also click
                if hand is not None and fist(hand):
                    return True, None
                self.switch_fist = False
            if hand is None or not horns(hand) or pinch(hand):
                self.horns_since = None
                return False, None
            if self.horns_since is None:
                self.horns_since = now
            if now - self.horns_since < SWITCH_HOLD:
                return True, None
            self.switch_at, self.switch_seen, self.switch_x = now, now, hand[9].x
            self.actions.switch_start()
            return True, "Window Switcher: move left or right, fist to choose"
        chosen = now - self.switch_at >= SWITCH_LIMIT or len(hands) > 1
        if hand is not None:
            self.switch_seen = now
            if fist(hand):
                chosen = self.switch_fist = True
            else:
                moved = hand[9].x - self.switch_x
                if abs(moved) >= SWITCH_STEP:
                    self.switch_x = hand[9].x
                    way = "right" if moved > 0 else "left"
                    self.actions.press(way)
                    return True, f"Window Switcher: {way}"
        elif not hands:
            chosen = chosen or now - self.switch_seen > SWITCH_GONE
        if not chosen:
            return True, None
        self._end_switch()
        self.two_hands_at = max(self.two_hands_at, now + 0.5)  # no swipe right after
        return True, "Window Switcher: chosen"

    def _end_switch(self) -> None:
        self.horns_since = None
        if self.switch_at is not None:
            self.switch_at = None
            self.actions.switch_end()

    def release(self) -> None:
        """Drop whatever is being dragged and let go of Alt."""
        self._end_switch()
        self.release_pinch()

    def release_pinch(self) -> None:
        self.pinch_since = None
        if self.dragging:
            self.dragging = False
            self.actions.mouse_up()

    def _pinch(self, hands, now) -> tuple[bool, str | None]:
        """Returns (the pinch owns this frame, text to show)."""
        limit = PINCH_OPEN if self.pinch_since is not None else PINCH_CLOSE
        if len(hands) == 1 and pinch(hands[0], limit):
            self.pinch_seen = now
            knuckle = hands[0][5]  # steadier than the fingertips while they open and close
            if self.pinch_since is None:
                self.pinch_since, self.grip = now, (knuckle.x, knuckle.y)
            if not self.dragging:
                self.grip = (knuckle.x, knuckle.y)
                if now - self.pinch_since < PINCH_HOLD:
                    return True, None
                self.dragging = True
                self.actions.mouse_down()
                return True, "Pinch: Grab"
            dx, dy = ((new - old) / 0.6 * size / self.smoothening
                      for new, old, size in zip((knuckle.x, knuckle.y), self.grip, self.screen))
            if math.hypot(dx, dy) > 2:
                self.actions.drag(round(dx), round(dy))
                # Only the part that was moved is used up, so smoothing does not lose distance.
                self.grip = tuple(old + (new - old) / self.smoothening
                                  for new, old in zip((knuckle.x, knuckle.y), self.grip))
            return True, None
        if self.pinch_since is None:
            return False, None
        if len(hands) < 2 and now - self.pinch_seen <= PINCH_GRACE:
            return True, None
        dropped = self.dragging
        self.release_pinch()
        if dropped:  # the opening hand must not swipe a window away
            self.two_hands_at = max(self.two_hands_at, now + 0.5)
        return dropped, "Pinch: Drop" if dropped else None

    def update(self, hands: list, now: float | None = None) -> str | None:
        """hands: a list of landmark lists (one per hand). Returns text to show, if an action ran."""
        now = time.time() if now is None else now
        if not self.dragging:
            switching, text = self._switch(hands, now)
            if switching:
                self.release_pinch()
                self.prev_y = self.active = None
                self.slider.reset()
                self.swipe.reset()
                return text
        pinching, text = self._pinch(hands, now)
        if pinching:
            self.prev_y = self.active = None
            self.slider.reset()
            self.swipe.reset()
            return text
        down = len(hands) == 1 and two_down(hands[0])
        if down:
            self.down_seen = now
        elif now - self.down_seen > CLOSE_TAB_GRACE:
            self.tab_closed = False
        three = len(hands) == 1 and three_up(hands[0])
        sliding, moved = self.slider.update(hands[0][9].y if three else None, now)
        if down:
            self.prev_y = None
            self.slider.reset()
            if not self.tab_closed and self._hold("close_tab", now, hold=CLOSE_TAB_HOLD):
                self.tab_closed = True
                self.actions.hotkey("ctrl", "w")
                return "Two Fingers Down: Close Tab"
            return None
        if sliding and len(hands) < 2:  # no other gesture while adjusting volume
            self.prev_y = self.active = None
            if moved:
                press_steps(moved)
                return f"Volume {'+' if moved > 0 else '-'}{abs(moved) * 2}%"
            return None
        # A clap can show as one moving hand for a moment, so two hands block swiping.
        if len(hands) == 2:
            self.two_hands_at = max(self.two_hands_at, now)
        palm = (len(hands) == 1 and now - self.two_hands_at > SWIPE_TIME and all_five_up(hands[0]))
        direction = self.swipe.update(hands[0][9] if palm else None, now)
        if direction:
            self.prev_y = self.active = None
            if direction == "up":
                self.actions.maximize()
                return "Swipe Up: Maximize Window"
            if direction == "down":
                self.actions.minimize()
                return "Swipe Down: Minimize Window"
            self.actions.move_window(direction)
            return f"Swipe {direction.title()}: Window to {direction.title()} Monitor"
        if not hands:
            self.prev_y = None
        liked = len(hands) == 1 and thumbs_up(hands[0])
        if liked:
            self.thumb_seen = now
        elif now - self.thumb_seen > CLOSE_TAB_GRACE:
            self.played = False
        if not hands:
            return None
        if liked:
            self.prev_y = None
            if not self.played and self._hold("play_pause", now, hold=PLAY_HOLD):
                self.played = True
                self.actions.press("playpause")
                return "Thumbs Up: Play / Pause"
            return None
        if len(hands) == 2:
            self.prev_y = self.active = None
            apart, size = _palms(hands)
            if diamond(hands):
                self.diamond_at, self.diamond_gap, self.apart_at = now, apart, float("-inf")
                return None
            if now - self.diamond_at <= DIAMOND_TIME:  # pulling apart, so not a clap
                if apart - self.diamond_gap >= DIAMOND_PULL * size:
                    self.diamond_at = float("-inf")
                    self.two_hands_at = now + 1.5  # lowering the hands must not swipe
                    self.actions.fullscreen()
                    return "Diamond: Full Screen"
                return None
            gap = _clap_gap(hands)
            if gap is not None and gap > CLAP_APART:
                self.apart_at = now
            elif (gap is not None and gap < CLAP_TOUCH and now - self.apart_at <= CLAP_TIME
                    and now - self.last_action >= 2.0):
                self.apart_at, self.last_action = float("-inf"), now
                self.actions.hotkey("alt", "f4")
                return "Clap: Alt + F4"
            return None
        lms = hands[0]
        index, middle, ring, pinky = (_up(lms, t, p) for t, p in ((8, 6), (12, 10), (16, 14), (20, 18)))
        thumb = _thumb_out(lms)
        if index and not middle and not ring and not pinky:  # cursor
            margin = 0.2
            nx = min(max((lms[8].x - margin) / (1 - 2 * margin), 0.0), 1.0)
            ny = min(max((lms[8].y - margin) / (1 - 2 * margin), 0.0), 1.0)
            x = self.cursor[0] + (nx * self.screen[0] - self.cursor[0]) / self.smoothening
            y = self.cursor[1] + (ny * self.screen[1] - self.cursor[1]) / self.smoothening
            if math.hypot(x - self.cursor[0], y - self.cursor[1]) > 2:
                self.actions.move(x, y)
                self.cursor = (x, y)
            self.active = None
        elif index and middle and not ring and not pinky:  # scroll
            text = None
            if self.prev_y is not None:
                dy = lms[8].y - self.prev_y
                if abs(dy) > 0.005:
                    amount = int(-dy * 3000)
                    self.actions.scroll(amount)
                    text = "Scroll Up" if amount > 0 else "Scroll Down"
            self.prev_y = lms[8].y
            self.active = None
            return text
        elif not thumb and not index and not middle and not ring and not pinky:
            self.prev_y = None
            if self._hold("left_click", now):
                self.actions.click()
                return "Fist: Left Click"
        elif thumb and not (index or middle or ring or pinky):  # thumb left / right
            self.prev_y = None
            dx = lms[4].x - lms[2].x
            if dx > 0.035 and self._hold("yt_forward", now):
                self.actions.press("right")
                return "Thumb Right: +5s"
            if dx < -0.035 and self._hold("yt_backward", now):
                self.actions.press("left")
                return "Thumb Left: -5s"
            if abs(dx) <= 0.035:
                self.active = None
        else:
            self.prev_y = None
            self.active = None
        return None


class Actions:
    """The real mouse and keyboard (pyautogui). A moved cursor in a screen corner is ignored, not fatal."""

    def __init__(self):
        import pyautogui
        pyautogui.PAUSE = 0
        self.gui = pyautogui

    def size(self):
        return tuple(self.gui.size())

    def _do(self, name, *args):
        try:
            getattr(self.gui, name)(*args)
        except self.gui.FailSafeException:
            pass

    move = lambda self, x, y: self._do("moveTo", x, y)
    scroll = lambda self, n: self._do("scroll", n)
    click = lambda self: self._do("click")
    press = lambda self, key: self._do("press", key)
    hotkey = lambda self, *keys: self._do("hotkey", *keys)
    minimize = lambda self: minimize_window()
    maximize = lambda self: maximize_window()
    fullscreen = lambda self: youtube_fullscreen(self.press)
    mouse_down = lambda self: self._do("mouseDown")
    def switch_start(self):
        self._do("keyDown", "alt")
        self._do("press", "tab")

    def switch_end(self):
        # The corner fail-safe would otherwise leave Alt stuck down.
        safe, self.gui.FAILSAFE = self.gui.FAILSAFE, False
        try:
            self.gui.keyUp("alt")
        finally:
            self.gui.FAILSAFE = safe

    drag = lambda self, dx, dy: self._do("moveRel", dx, dy)

    def mouse_up(self):
        # The corner fail-safe would otherwise leave the button stuck down.
        safe, self.gui.FAILSAFE = self.gui.FAILSAFE, False
        try:
            self.gui.mouseUp()
        finally:
            self.gui.FAILSAFE = safe
    move_window = lambda self, direction: move_window(direction)


class Camera:
    """Starts and stops the camera loop in a background thread and keeps the latest preview frame."""

    def __init__(self, actions_factory=Actions, model_path: Path = MODEL_PATH):
        self.actions_factory = actions_factory
        self.model_path = model_path
        self.thread = None
        self.stop_event = threading.Event()
        self.lock = threading.Condition()
        self.jpeg: bytes | None = None
        self.seq = 0
        self.last_asked = 0.0  # the preview is only drawn and encoded while someone is watching
        self.error: str | None = None

    @property
    def on(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def status(self) -> dict:
        return {"on": self.on, "error": self.error}

    def frame(self, after: int = -1, wait: float = 0.0) -> tuple[int, bytes | None]:
        """The newest preview frame. With wait, holds until a frame newer than `after` exists."""
        with self.lock:
            self.last_asked = time.time()
            if wait and self.on and self.seq <= after:
                self.lock.wait(wait)
            return self.seq, (self.jpeg if self.on else None)

    def start(self) -> None:
        if self.on:
            return
        self.error, self.jpeg, self.seq = None, None, 0
        self.stop_event.clear()
        ready = threading.Event()
        self.thread = threading.Thread(target=self._run, args=(ready,), daemon=True)
        self.thread.start()
        ready.wait(30)  # loading the hand model can take a while the first time
        if self.error:
            self.thread.join(2)
            raise ToolError(self.error)

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread:
            self.thread.join(5)
        self.thread, self.jpeg = None, None

    def _run(self, ready: threading.Event) -> None:
        cap = landmarker = engine = None
        try:
            try:
                import cv2
                import mediapipe as mp
                actions = self.actions_factory()
            except ImportError as problem:
                # Shows the real cause, such as a different Python or a package that failed to load.
                self.error = (f"Camera package problem: {problem}. Install with the same Python that runs "
                              f"JARVIS: {sys.executable} -m pip install -r requirements.txt")
                return
            try:
                from mediapipe.tasks import python as tasks
                from mediapipe.tasks.python import vision
                model = ensure_model(self.model_path)
                landmarker = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
                    base_options=tasks.BaseOptions(model_asset_path=str(model)),
                    running_mode=vision.RunningMode.VIDEO, num_hands=2,
                    min_hand_detection_confidence=0.7, min_tracking_confidence=0.5))
            except ToolError as problem:
                self.error = str(problem)
                return
            except Exception as problem:
                self.error = f"The hand tracking model could not be loaded: {problem}"
                return
            # DirectShow starts faster and lags less than the default Windows backend.
            cap = cv2.VideoCapture(0, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(0)
            if not cap.isOpened():
                self.error = "Could not open the camera. Is another app using it?"
                return
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cap.set(cv2.CAP_PROP_FPS, 30)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # always the newest picture, never a queue of old ones
            engine = GestureEngine(actions, actions.size())
            ready.set()
            shown, shown_at, last = "", 0.0, time.time()
            began, stamp = last, 0
            while not self.stop_event.is_set():
                ok, img = cap.read()
                if not ok:
                    self.error = "The camera stopped sending pictures."
                    return
                img = cv2.flip(img, 1)
                frame = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
                stamp = max(int((time.time() - began) * 1000), stamp + 1)  # must always increase
                found = landmarker.detect_for_video(frame, stamp).hand_landmarks or []
                try:
                    text = engine.update(found)
                except Exception:  # one bad frame must not stop the camera
                    text = None
                if text:
                    shown, shown_at = text, time.time()
                if time.time() - self.last_asked > 2:  # preview hidden: skip drawing and encoding
                    continue
                h, w, _ = img.shape
                for hand in found:
                    points = [(int(p.x * w), int(p.y * h)) for p in hand]
                    for a, b in CONNECTIONS:
                        cv2.line(img, points[a], points[b], (255, 200, 0), 2)
                    for point in points:
                        cv2.circle(img, point, 4, (0, 0, 255), -1)
                    for index, label in TIPS.items():
                        cv2.putText(img, label, (points[index][0] - 20, points[index][1] - 10),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 0), 2)
                now = time.time()
                cv2.putText(img, f"FPS: {int(1 / max(now - last, 1e-3))}", (10, 30), cv2.FONT_HERSHEY_PLAIN, 2, (0, 255, 0), 2)
                last = now
                if shown and now - shown_at < 1.5:
                    cv2.putText(img, shown, (10, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)
                name = gesture_name(found)
                (width, _), _ = cv2.getTextSize(name, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)
                for colour, thickness in (((0, 0, 0), 5), ((0, 255, 255), 2)):  # dark outline, then text
                    cv2.putText(img, name, (w - width - 10, h - 12),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, colour, thickness)
                done, buffer = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
                if done:
                    with self.lock:
                        self.jpeg, self.seq = buffer.tobytes(), self.seq + 1
                        self.lock.notify_all()
        except Exception:
            self.error = self.error or "The camera stopped unexpectedly."
        finally:
            if engine is not None:
                engine.release()  # the camera must not stop with the button held
            if cap is not None:
                cap.release()
            if landmarker is not None:
                landmarker.close()
            ready.set()
