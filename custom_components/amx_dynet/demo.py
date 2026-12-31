"""In-memory appliances. Synthetic addresses never leave the demo entry."""

from .const import SAMPLES

POINTS = {**SAMPLES}
DEVICES = {}
VALUES = {"light 1 1": 145, "channel 1 5": True, "level 1 2": 234}
ACTIONS = {}

for number, (kind, title, room, buttons) in enumerate(
    [
        ("switch", "מנורה", "סלון", ("on", "off")),
        ("fan", "מאוורר", "חדר שינה", ("on", "off")),
        ("cover", "תריס", "סלון", ("open", "close", "stop")),
        ("climate", "מזגן", "חדר שינה", ("cool", "off", "heat")),
        (
            "media_player",
            "טלוויזיה",
            "סלון",
            ("on", "off", "play", "pause", "volume_up", "volume_down"),
        ),
    ],
    start=1,
):
    uid = f"de000000000{number}"
    links = {}
    for index, slot in enumerate(buttons, start=1):
        key = f"channel {number + 1} {index}"
        links[slot] = key
        POINTS[key] = {"type": "button", "name": f"{title} · {slot}", "room": room}
        ACTIONS[key] = (uid, slot)
    flag = "closed" if kind == "cover" else "state"
    key = f"channel {number + 1} 20"
    links[flag] = key
    POINTS[key] = {"type": "indicator", "name": f"חיווי · {title}", "room": room}
    VALUES[key] = kind in ("cover", "climate")
    if kind == "climate":
        links.update(current="level 1 2", target="level 1 3", heating="channel 5 21")
        POINTS[links["target"]] = {
            "type": "number",
            "name": "טמפרטורת יעד",
            "room": room,
            "min": 18,
            "max": 28,
        }
        POINTS[links["heating"]] = {
            "type": "indicator",
            "name": "מצב חימום",
            "room": room,
        }
        VALUES.update({"level 1 3": 23, "channel 5 21": False})
    DEVICES[uid] = {
        "kind": kind,
        "name": title,
        "room": room,
        "links": links,
        "enabled": True,
    }


def simulate(hub, key, level):
    if action := ACTIONS.get(key):
        uid, slot = action
        links = DEVICES[uid]["links"]
        if slot in ("on", "off", "heat", "cool"):
            hub._record(links["state"], slot != "off")
            if "heating" in links:
                hub._record(links["heating"], slot == "heat")
        elif slot in ("open", "close"):
            hub._record(links["closed"], slot == "close")
    elif key == "level 1 3":
        hub._record(key, level)
    else:
        if key == "channel 1 6":
            level = 0 if hub.values["light 1 1"] else 200
        elif key == "preset 1 4":
            level = 0
        hub._record("light 1 1", level)
        hub._record("channel 1 5", bool(level))
    hub.last = key
    hub.notify()
