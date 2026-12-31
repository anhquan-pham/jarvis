"""Shared by app and page control: searching by name, and checking that a click did something."""
import time
from typing import Callable

FIND_LIMIT = 10   # matching items returned by a search
CHANGE_WAIT = 3.0  # seconds to wait for a click to show
STEP = 0.2
NO_CHANGE = ("No change was seen after the click. It may not have worked, or the result opened "
             "somewhere else. Check before clicking again.")


def words(find: str) -> list[str]:
    return find.lower().split()


def matches(description: str, find: str) -> bool:
    lowered = description.lower()
    return all(word in lowered for word in words(find))


def wait_for_change(read: Callable, before, sleep: Callable[[float], None] | None = None):
    """Wait until read() differs from before and has settled.

    Returns (True, last reading) if it changed, (False, last) if it stayed the same,
    and (None, None) if it could not be read.
    """
    sleep = sleep or time.sleep
    deadline = time.monotonic() + CHANGE_WAIT
    last = None
    while True:
        sleep(STEP)
        now = read()
        if now is not None and now != before and now == last:
            return True, now
        last = now
        if time.monotonic() >= deadline:
            if now is None:
                return None, None
            return now != before, now
