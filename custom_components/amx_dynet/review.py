"""Compare a human checklist with mapped functions. Never infer success from feedback."""

from collections import defaultdict
from .const import WRITES
from .pages import SENSITIVE

MAX_LABELS = 512


def targets(points, devices):
    return {**points, **{"@" + uid: device for uid, device in devices.items()}}


def normalize_label(text):
    return " ".join(text.split()).casefold()


def matching(labels, slots, links):
    """Unique name matches are suggestions, kept distinct from manual links."""
    names = defaultdict(set)
    for key, item in slots.items():
        name = item["name"]
        room = item.get("room", "")
        for label in (name, key, f"{room} · {name}" if room else name):
            names[normalize_label(label)].add(key)
    result = []
    for label in labels:
        manual = links.get(label)
        choices = names[normalize_label(label)]
        if manual is not None:
            key = manual if manual in slots else ""
        else:
            key = next(iter(choices)) if len(choices) == 1 else ""
        result.append(
            {"name": label, "key": key, "suggested": bool(key and manual is None)}
        )
    return result


def revised(previous, points, devices, *, reset=False):
    """Keep expectations, invalidate tests and manual links for changed functions."""
    review = previous.get("review", {})
    old_points = previous.get("points", {})
    old_devices = previous.get("devices", {})
    keep = set()
    if not reset:
        keep = {key for key, item in points.items() if old_points.get(key) == item}
        for uid, item in devices.items():
            if old_devices.get(uid) == item and set(item["links"].values()) <= keep:
                keep.add("@" + uid)
    return {
        "labels": review.get("labels", []),
        "links": {
            k: v for k, v in review.get("links", {}).items() if v in keep or v == ""
        },
        "marks": {k: v for k, v in review.get("marks", {}).items() if k in keep},
    }


def validate_label(value):
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 120
        or not value.strip()
        or not value.isprintable()
        or SENSITIVE.search(value)
    ):
        raise ValueError
    return value.strip()


def changed(review, change, items, verifiable):
    """Only edit checklist labels, manual links and field-test results."""
    labels = list(review.get("labels", []))
    links = dict(review.get("links", {}))
    marks = dict(review.get("marks", {}))
    action = change.get("action")
    key = change.get("key")
    name = change.get("name")
    if action == "add":
        incoming = change.get("labels")
        if not isinstance(incoming, list) or not 1 <= len(incoming) <= MAX_LABELS:
            raise ValueError
        known = {normalize_label(label) for label in labels}
        for value in incoming:
            label = validate_label(value)
            ident = normalize_label(label)
            if ident not in known:
                labels.append(label)
                known.add(ident)
        if len(labels) > MAX_LABELS:
            raise ValueError
    elif action == "match":
        # Recompute the suggestions on the server, including ambiguity checks.
        selected = change.get("labels")
        if not isinstance(selected, list) or not 1 <= len(selected) <= MAX_LABELS:
            raise ValueError
        suggestions = {
            row["name"]: row["key"]
            for row in matching(labels, items, links)
            if row["suggested"]
        }
        for label in selected:
            if not isinstance(label, str) or label not in suggestions:
                raise ValueError
            links[label] = suggestions[label]
    elif action == "remove" and name in labels:
        labels.remove(name)
        links.pop(name, None)
    elif (
        action == "link"
        and name in labels
        and isinstance(key, str)
        and (not key or key in items)
    ):
        links[name] = key
    elif action == "mark" and isinstance(key, str) and key in items:
        mark = change.get("mark")
        if mark == "pending":
            marks.pop(key, None)
        elif mark == "issue" or (mark == "ok" and key in verifiable):
            marks[key] = mark
        else:
            raise ValueError
    else:
        raise ValueError
    return {"labels": labels, "links": links, "marks": marks}


def mode_for(item):
    if "kind" in item:
        return "control" if item["enabled"] else "planned"
    if "proposal" in item:
        return "planned"
    return "control" if item["type"] in WRITES else "feedback"
