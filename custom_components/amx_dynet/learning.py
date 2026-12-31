"""Recent supported feedback only, scoped to one active connection."""

from collections import deque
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
