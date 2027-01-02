"""Read NI WebConsole notifications already enabled by the owner."""

from . import webconsole
from .const import AMX, normalize
from .studio import MAX_EVENTS, _WEBCONSOLE

_PATH = "/web/devices/system-diagnosticMessages.xml"
_ROOT = "system-diagnosticMessages"
# One initial baseline plus a full session of push and release edges.
_MAX_EDGES = 3 * MAX_EVENTS
Row = tuple[str, bool, int, int, str]


def _origin(device, system):
    if (
        type(device) is not int
        or not 10000 <= device <= 19999
        or type(system) is not int
        or not 1 <= system <= 65535
    ):
        raise webconsole.WebError("invalid_response")
    return device, system


def fetch(settings) -> list[Row]:
    """Read a single batch in the executor. Only numeric button metadata survives."""
    origin = None
    if "device" in settings or "system" in settings:
        origin = _origin(settings.get("device"), settings.get("system"))
    # No query parameters. The separate notification configuration is untouched.
    root = webconsole._request(settings, _PATH, expected_root=_ROOT)
    result = []
    for item in root.findall("d"):
        text = item.text
        if len(item) or not text or len(text) > 512:
            continue
        match = _WEBCONSOLE.fullmatch(text.strip(" \t\r\n").replace("\t", " "))
        if not match:
            continue
        device, system = int(match["device"]), int(match["system"])
        if not 1 <= system <= 65535 or (origin and origin != (device, system)):
            continue
        try:
            key = normalize(f"channel {match['port']} {match['number']}", AMX)
        except ValueError:
            continue
        stamp = " ".join((match["stamp"] or "").split())
        release = match["action"].upper() == "RELEASE"
        result.append((stamp, release, device, system, key))
    return result


class Capture:
    """Keep one panel's deduplication history for the lifetime of a session."""

    def __init__(self, device: int, system: int):
        self._origin = _origin(device, system)
        self._seen: set[tuple[str, bool, str]] = set()
        self._held: set[str] = set()
        self._last_unstamped: list[Row] = []
        self.skipped = 0

    def feed(self, rows: list[Row], baseline=False) -> list[str]:
        """Suppress old snapshots before applying edges, including old releases."""
        if baseline:
            self._seen.clear()
            self._held.clear()
            self._last_unstamped = []
        if len(rows) > MAX_EVENTS:
            raise webconsole.WebError("invalid_response")
        batch = [row for row in rows if row[2:4] == self._origin]
        self.skipped += len(rows) - len(batch)
        # A controller may replay the last batch. Without timestamps two
        # identical consecutive batches could also be real taps. Count one.
        if batch and batch == self._last_unstamped:
            self.skipped += len(batch)
            return []
        self._last_unstamped = batch if not any(row[0] for row in batch) else []
        presses = []
        for stamp, release, _, _, key in batch:
            if stamp:
                edge = (stamp, release, key)
                if edge in self._seen or len(self._seen) >= _MAX_EDGES:
                    self.skipped += 1
                    continue
                self._seen.add(edge)
            if baseline:
                continue
            if release:
                self._held.discard(key)
            elif key in self._held or len(self._held) >= MAX_EVENTS:
                self.skipped += 1
            else:
                self._held.add(key)
                presses.append(key)
        return presses
