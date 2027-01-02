"""Per-entry admin learning sessions. Only explicit save changes HA options."""

from uuid import uuid4

from homeassistant.components import websocket_api
import voluptuous as vol

from . import review
from .const import AMX, DEMO, DOMAIN, DYNET
from .inventory import from_feedback, from_studio, mappings, offer_button, role
from .profile import MAX_POINTS
from .studio import parse_notifications


class Session:
    """One shared in-memory preview per hub, with optimistic concurrency checks."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.source = ""
        self.ticket = uuid4().hex
        self.studio = {}
        self.skipped = 0

    @staticmethod
    def available(hub):
        if hub.mode == DEMO:
            return True
        return bool(
            hub.writer
            and not hub.writer.is_closing()
            and (
                (
                    hub.mode == AMX
                    and hub.panel_id
                    and hub.status in ("ready", "waiting")
                )
                or (hub.mode == DYNET and hub.status in ("ready", "listening"))
            )
        )

    def preview(self, hub, *, pulse=False):
        walk = hub.walk.snapshot()
        groups = walk.pop("groups")
        guide = hub.walk.guide()
        if guide and guide["phase"] == "done" and walk["active"]:
            # The clock can cross the last boundary between snapshots.
            walk = hub.walk.snapshot()
            groups = walk.pop("groups")
        if pulse and guide and walk["active"]:
            # During paced learning send the current instruction only.
            current = guide["index"]
            return {
                "active": True,
                "ticket": self.ticket,
                "source": self.source,
                "events": walk["events"],
                "guide": {
                    "phase": guide["phase"],
                    "index": current,
                    "remaining_ms": guide["remaining_ms"],
                    "labels": guide["labels"],
                    "current": guide["slots"][current],
                },
            }
        sources = self.studio if self.source == "studio" else from_feedback(groups)
        if self.source == "studio":
            walk.update(
                reason="imported", events=sum(i.count for i in sources.values())
            )
        return {
            **walk,
            "guide": guide,
            "ticket": self.ticket,
            "source": self.source,
            "available": self.available(hub),
            "free": MAX_POINTS - len(hub.points),
            "skipped": self.skipped,
            "recent": groups[-3:],
            "origins": {
                name: {
                    "count": inv.count,
                    "rows": [
                        {
                            **row,
                            "role": role(self.source, key),
                            "existing": hub.points.get(key, {}).get("name"),
                            "can_offer": offer_button(
                                self.source, key, hub.points.get(key, {})
                            ),
                        }
                        for key, row in inv.rows.items()
                    ],
                }
                for name, inv in sources.items()
            },
        }

    def change(self, hass, entry, msg, parsed):
        hub = entry.runtime_data
        walk = hub.walk
        snapshot = walk.snapshot()
        action = msg["action"]
        if action == "start" and not self.source and self.available(hub):
            if "labels" in msg and not isinstance(msg["labels"], list):
                raise ValueError
            if not walk.start(msg.get("labels")):
                raise ValueError
            self.source = "live"
        elif action == "stop" and self.source == "live":
            walk.stop()
        elif action == "discard" and not snapshot["active"]:
            walk.clear()
            self.reset()
        elif action == "import" and not self.source and hub.mode == AMX and parsed:
            events, skipped = parsed
            self.studio = from_studio(events)
            self.source = "studio"
            self.skipped = skipped + msg.get("omitted", 0)
        elif action == "sample" and hub.mode == DEMO and snapshot["active"]:
            # Exercise the live display with a synthetic observation only.
            keys = ("channel 1 5", "level 1 2", "light 1 1", "channel 1 5")
            walk.record(keys[snapshot["events"] % len(keys)], True)
            return
        elif action == "save" and self.source and not snapshot["active"]:
            sources = (
                self.studio
                if self.source == "studio"
                else from_feedback(snapshot["groups"])
            )
            selected = sources.get(msg.get("origin"))
            if not selected:
                raise ValueError
            offers = msg.get("offers", ())
            names = msg.get("names", {})
            if not names and not offers and msg.get("checklist") and hub.mode != DEMO:
                # A completely silent guided pass can still keep its checklist.
                options = dict(entry.options)
            else:
                points = mappings(
                    selected,
                    names,
                    self.source,
                    hub.mode,
                    hub.points,
                    offers=offers,
                )
                options = {**entry.options, "points": points}
            if offers and "review" in options:
                options["review"] = review.revised(
                    entry.options, options["points"], hub.devices
                )
            if msg.get("checklist"):
                guide = walk.guide()
                if not guide:
                    raise ValueError
                options["review"] = review.changed(
                    options.get("review", {}),
                    {"action": "add", "labels": guide["labels"]},
                    {},
                    set(),
                )
            hass.config_entries.async_update_entry(entry, options=options)
            walk.clear()
            self.reset()
        else:
            raise ValueError
        self.ticket = uuid4().hex


def _loaded(hass, msg):
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if (
        not entry
        or entry.domain != DOMAIN
        or entry.state.name != "LOADED"
        or not getattr(entry, "runtime_data", None)
        or entry.runtime_data.mode not in (AMX, DYNET, DEMO)
        or entry.modified_at.isoformat() != msg["revision"]
        or entry.runtime_data._suspended
        or not entry.runtime_data._current_mapping()
    ):
        return None
    return entry


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/learn",
        vol.Required("entry_id"): str,
        vol.Required("revision"): str,
        vol.Required("action"): vol.In(
            ["status", "pulse", "start", "stop", "discard", "save", "import", "sample"]
        ),
        vol.Optional("ticket"): str,
        vol.Optional("origin"): str,
        vol.Optional("names"): dict,
        vol.Optional("labels"): list,
        vol.Optional("offers"): list,
        vol.Optional("checklist"): bool,
        vol.Optional("text"): str,
        vol.Optional("omitted"): vol.All(int, vol.Range(min=0, max=524288)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def learn(hass, connection, msg):
    """The only external input is user-supplied WebConsole or Studio notification text."""
    entry = _loaded(hass, msg)
    if entry is None:
        connection.send_error(msg["id"], "stale", "Reload the connection.")
        return
    hub = entry.runtime_data
    if not hasattr(hub, "learning_session"):
        hub.learning_session = Session()
    session = hub.learning_session
    action = msg["action"]
    if action in ("status", "pulse"):
        if action == "pulse" and msg.get("ticket") != session.ticket:
            connection.send_error(msg["id"], "stale", "Session changed.")
            return
        connection.send_result(msg["id"], session.preview(hub, pulse=action == "pulse"))
        return
    if msg.get("ticket") != session.ticket:
        connection.send_error(msg["id"], "stale", "Session changed.")
        return
    parsed = None
    if action == "import":
        text = msg.get("text", "")
        if hub.mode != AMX or session.source or not 0 < len(text) <= 524288:
            connection.send_error(msg["id"], "invalid", "Invalid source or size.")
            return
        try:
            parsed = await hass.async_add_executor_job(parse_notifications, text)
        except ValueError:
            connection.send_error(
                msg["id"], "no_events", "No supported inputs or file too large."
            )
            return
        if (
            _loaded(hass, msg) is not entry
            or entry.runtime_data is not hub
            or session.ticket != msg["ticket"]
        ):
            connection.send_error(msg["id"], "stale", "Session changed.")
            return
    try:
        session.change(hass, entry, msg, parsed)
    except (ValueError, TypeError):
        connection.send_error(
            msg["id"], "invalid", "Check the learning session and selection."
        )
        return
    if action == "save":
        connection.send_result(
            msg["id"], {"saved": len(msg.get("names", {})) + len(msg.get("offers", ()))}
        )
    else:
        connection.send_result(msg["id"], session.preview(hub))
