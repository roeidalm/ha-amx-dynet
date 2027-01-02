"""Recent supported feedback only, scoped to one active connection."""

from collections import Counter, deque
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


class _Guide:
    """Assign incoming keys to fixed time slots, independent of arrival count."""

    INTRO = 3
    STEP = 6
    PRESS = 4
    MAX_LABELS = 120

    def __init__(self, labels, now):
        from .review import normalize_label, validate_label

        if not isinstance(labels, list) or not 1 <= len(labels) <= self.MAX_LABELS:
            raise ValueError
        self.labels = [validate_label(name) for name in labels]
        if any(len(name) > 75 for name in self.labels) or len(
            {normalize_label(name) for name in self.labels}
        ) != len(self.labels):
            raise ValueError
        self.first = now + self.INTRO
        self.deadline = self.first + self.STEP * len(self.labels)
        self.samples: list[dict[str, bool]] = [{} for _ in self.labels]
        self.background: set[str] = set()
        self.ignored = 0

    def record(self, now, key, changed):
        index, offset = divmod(now - self.first, self.STEP)
        if index < 0 or offset >= self.PRESS:
            self.background.add(key)
            self.ignored += 1
            return
        slot = self.samples[int(index)]
        slot[key] = slot.get(key, False) or bool(changed)

    def snapshot(self, now, active):
        index = int((now - self.first) // self.STEP)
        start = self.first + index * self.STEP
        if not active:
            phase, until = "done", now
        elif index < 0:
            phase, until = "intro", self.first
        elif now < start + self.PRESS:
            phase, until = "press", start + self.PRESS
        else:
            phase, until = "rest", start + self.STEP

        # A later event can invalidate a formerly unique match. Include keys
        # seen during the intro and rest windows as possible background noise.
        uses = Counter(self.background)
        for sample in self.samples:
            uses.update(sample.keys())
        slots = []
        for i, (name, sample) in enumerate(zip(self.labels, self.samples, strict=True)):
            key = ""
            if i >= index:
                status = (
                    ("pending" if i == index else "waiting") if active else "incomplete"
                )
            elif not sample:
                status = "missing"
            elif len(sample) > 1:
                status = "multiple"
            else:
                signal, changed = next(iter(sample.items()))
                if uses[signal] > 1:
                    status = "shared"
                elif not changed:
                    status = "uncertain"
                else:
                    status, key = "unique", signal
            slots.append(
                {"name": name, "keys": list(sample), "status": status, "key": key}
            )
        return {
            "labels": self.labels.copy(),
            "index": max(0, min(index, len(slots) - 1)),
            "phase": phase,
            "remaining_ms": ceil((until - now) * 1000),
            "slots": slots,
            "ignored": self.ignored,
        }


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
        self._guide = None
        self._ended = 0.0

    def _finish(self, reason, now):
        self._reason = reason
        self._ended = now

    def _recording(self, now):
        # Check expiry even on a quiet connection, without scheduling a timer.
        if self._reason == "recording" and now >= self._deadline:
            self._finish("completed" if self._guide else "timeout", self._deadline)
        return self._reason == "recording"

    def start(self, labels=None) -> bool:
        """Leave an ongoing session intact if two clients request a start."""
        now = monotonic()
        if self._recording(now):
            return False
        guide = _Guide(labels, now) if labels is not None else None
        self.clear()
        self._guide = guide
        self._reason = "recording"
        self._deadline = guide.deadline if guide else now + self.DURATION
        return True

    def stop(self, reason="stopped"):
        """Keep the recorded groups and the first reason for stopping."""
        if reason not in ("stopped", "disconnected", "changed"):
            raise ValueError("Invalid stop reason")
        now = monotonic()
        if self._recording(now):
            self._finish(reason, now)

    def record(self, key: str, changed: bool):
        """Count repeats too. A change alone cannot establish a button press."""
        if self._reason != "recording":
            return
        now = monotonic()
        if not self._recording(now):
            return
        if not self._groups or now >= self._last + self.GAP:
            if len(self._groups) >= self.MAX_GROUPS:
                self._finish("full", now)
                return
            self._groups.append({})
        if self._guide:
            self._guide.record(now, key, changed)
        # Dict insertion order preserves the first occurrence within each burst.
        self._groups[-1][key] = None
        self._last = now
        self._events += 1
        if self._events >= self.MAX_EVENTS:
            self._finish("full", now)

    def guide(self) -> dict | None:
        """Freeze interrupted time slots so they cannot become matches later."""
        if not self._guide:
            return None
        now = monotonic()
        active = self._recording(now)
        return self._guide.snapshot(now if active else self._ended, active)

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
