"""Shared mapping conventions for the two transports."""

from . import icsp

DOMAIN = "amx_dynet"
AMX = "amx"
DYNET = "dynet"
DEMO = "demo"
LISTEN = "listen"
TYPES = {
    "channel": ("indicator", "button"),
    "level": ("value", "dimmer", "temp", "temp10"),
    "light": ("dimmer",),
    "preset": ("button",),
}
PLATFORMS = {
    "indicator": "binary_sensor",
    "button": "button",
    "value": "sensor",
    "temp": "sensor",
    "temp10": "sensor",
    "dimmer": "light",
}
SAMPLES = {
    "light 1 1": {"type": "dimmer", "name": "סלון"},
    "preset 1 4": {"type": "button", "name": "כיבוי סלון"},
    "level 1 2": {"type": "temp10", "name": "טמפרטורה במטבח"},
    "channel 1 5": {"type": "indicator", "name": "מצב תאורה"},
    "channel 1 6": {"type": "button", "name": "החלפת מצב תאורה"},
}


def normalize(value, mode):
    kind, p, n = value.lower().split()
    allowed = ("level", "channel") if mode == AMX else ("light", "preset")
    if kind not in allowed:
        raise ValueError
    p, n = int(p), int(n)
    if mode == AMX:
        if not (
            1 <= p <= icsp.PORTS
            and 1 <= n <= (icsp.LEVELS if kind == "level" else icsp.CHANNELS)
        ):
            raise ValueError
    elif not (1 <= p <= 254 and 1 <= n <= 254):
        raise ValueError
    return f"{kind} {p} {n}"
