"""Recent supported feedback only, scoped to one active connection."""

from collections import deque
from math import ceil
from time import monotonic


class Learner:
    def __init__(self):
        self.events = deque(maxlen=1024)
        self.serial = 0

    def record(self, key, changed):
        self.serial += 1
        self.events.append((self.serial, key, changed))

    def mark(self, writer):
        return self.serial, monotonic(), writer

    def candidates(self, mark, writer):
        serial, started, previous = mark
        if (
            writer is None
            or writer is not previous
            or monotonic() - started > 90
            or self.serial - serial > self.events.maxlen
        ):
            raise ValueError("expired")
        choices = {}
        for seq, key, changed in reversed(self.events):
            if seq <= serial:
                break
            count, priority = choices.get(key, (0, False))
            choices[key] = count + 1, priority or changed
        return dict(sorted(choices.items(), key=lambda item: not item[1][1]))


class Walk:
    """A bounded, in-memory timeline of signal IDs observed on one connection."""

    DURATION = 20 * 60
    GAP = 1.3
    MAX_GROUPS = 512
    MAX_EVENTS = 4096

    def __init__(self):
        self.clear()

    def clear(self):
        self._reason = "idle"
        self._deadline = 0.0
        self._last = 0.0
        self._events = 0
        self._groups: list[dict[str, None]] = []

    def _recording(self, now):
        # Check expiry even on a quiet connection, without scheduling a timer.
        if self._reason == "recording" and now >= self._deadline:
            self._reason = "timeout"
        return self._reason == "recording"

    def start(self) -> bool:
        """Leave an ongoing session intact if two clients request a start."""
        now = monotonic()
        if self._recording(now):
            return False
        self.clear()
        self._reason = "recording"
        self._deadline = now + self.DURATION
        return True

    def stop(self, reason="stopped"):
        """Keep the recorded groups and the first reason for stopping."""
        if reason not in ("stopped", "disconnected", "changed"):
            raise ValueError("Invalid stop reason")
        if self._recording(monotonic()):
            self._reason = reason

    def record(self, key: str, changed: bool):
        """Count repeats too. A change alone cannot establish a button press."""
        if self._reason != "recording":
            return
        now = monotonic()
        if not self._recording(now):
            return
        if not self._groups or now >= self._last + self.GAP:
            if len(self._groups) >= self.MAX_GROUPS:
                self._reason = "full"
                return
            self._groups.append({})
        # Dict insertion order preserves the first occurrence within each burst.
        self._groups[-1][key] = None
        self._last = now
        self._events += 1
        if self._events >= self.MAX_EVENTS:
            self._reason = "full"

    def snapshot(self) -> dict:
        now = monotonic()
        active = self._recording(now)
        return {
            "active": active,
            "reason": self._reason,
            "remaining": ceil(self._deadline - now) if active else 0,
            "groups": [list(group) for group in self._groups],
            "events": self._events,
        }
