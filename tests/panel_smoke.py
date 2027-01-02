"""Check the admin-only sidebar and its API on loopback with a temporary HA installation."""

import asyncio
import aiohttp
import tempfile
import traceback
import logging
from pathlib import Path
from struct import pack
import sys
from unittest.mock import patch

from dynalite_devices_lib.dynet import DynetPacket
from homeassistant import bootstrap, loader
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY
from homeassistant.const import __version__
from homeassistant.core import HomeAssistant
from homeassistant.components import frontend

BASE = "http://127.0.0.1:17384"
DOMAIN = "amx_dynet"
PATH = "amx-dynet"


def check(value, msg):
    if not value:
        raise AssertionError(msg)


async def login(hass, session, group):
    user = await hass.auth.async_create_user(
        "Fixture " + group, group_ids=[group], local_only=True
    )
    check(user.is_admin == (group == GROUP_ID_ADMIN), "fixture access")
    refresh = await hass.auth.async_create_refresh_token(user, client_id=BASE)
    ws = await session.ws_connect("/api/websocket")
    check((await ws.receive_json())["type"] == "auth_required", "ws challenge")
    await ws.send_json(
        {"type": "auth", "access_token": hass.auth.async_create_access_token(refresh)}
    )
    check((await ws.receive_json())["type"] == "auth_ok", "ws login")
    return ws


async def demo_walk(learn, entry, guest):
    await learn(entry, ws=guest, expect="unauthorized")
    idle = await learn(entry)
    check(idle["available"] and idle["reason"] == "idle", "demo idle")
    await learn(entry, "start", idle, ws=guest, expect="unauthorized")
    await learn(entry, "start", expect="stale")
    live = await learn(entry, "start", idle)
    check(
        live["active"] and live["source"] == "live" and live["guide"] is None,
        "unguided demo started",
    )
    await learn(entry, "stop", idle, expect="stale")
    await learn(entry, "discard", live, expect="invalid")
    for _ in range(3):
        live = await learn(entry, "sample", live)
    rows = live["origins"]["live"]["rows"]
    check(
        live["events"] == 3
        and {row["key"]: row["role"] for row in rows}
        == {"channel 1 5": "indicator", "level 1 2": "value", "light 1 1": "value"},
        "demo feedback only",
    )
    stopped = await learn(entry, "stop", live)
    check(not stopped["active"] and stopped["reason"] == "stopped", "demo stopped")
    await learn(entry, "sample", stopped, expect="invalid")
    cleared = await learn(entry, "discard", stopped)
    check(not cleared["source"] and not cleared["events"], "demo discarded")
    print("Demo learning, admin-only access, stale tickets and discard PASS")


async def guided_demo(learn, entry, guest):
    """Check authorization, input validation and phase changes via the real API."""
    idle = await learn(entry)
    labels = ["מנורת שולחן"]
    await learn(entry, "start", idle, ws=guest, labels=labels, expect="unauthorized")
    for invalid in (
        [],
        [" "],
        ["Lamp", "Lamp"],
        ["a" * 76],
        [str(i) for i in range(121)],
    ):
        await learn(entry, "start", idle, labels=invalid, expect="invalid")
    check(await learn(entry) == idle, "rejected starts preserve the idle session")

    with patch(
        "custom_components.amx_dynet.learning.monotonic", return_value=100.0
    ) as clock:
        live = await learn(entry, "start", idle, labels=labels)
        guide = live["guide"]
        check(
            live["active"]
            and guide["labels"] == labels
            and guide["phase"] == "intro"
            and 0 < guide["remaining_ms"] <= 3000,
            "guided introduction",
        )
        await learn(entry, "pulse", idle, expect="stale")
        await learn(entry, "pulse", live, ws=guest, expect="unauthorized")
        await learn(entry, "sample", live, ws=guest, expect="unauthorized")
        clock.return_value += 4
        pulse = await learn(entry, "pulse", live)
        check(
            pulse["ticket"] == live["ticket"]
            and pulse["guide"]["current"]["name"] == labels[0]
            and pulse["guide"]["phase"] == "press"
            and "origins" not in pulse,
            "pulse carries only current instructions, without the inventory",
        )
        live = await learn(entry, "sample", live)
        check(
            live["events"] == 1
            and live["guide"]["phase"] == "press"
            and live["guide"]["index"] == 0,
            "only authorized demo input reaches the current step",
        )
        clock.return_value += 4
        check((await learn(entry))["guide"]["phase"] == "rest", "rest interval")
        clock.return_value += 2
        done = await learn(entry, "pulse", live)
        check(
            not done["active"]
            and done["reason"] == "completed"
            and done["guide"]["phase"] == "done"
            and done["guide"]["slots"][0]["status"] == "unique"
            and "live" in done["origins"],
            "automatic completion returns a full preview on the next pulse",
        )
        cleared = await learn(entry, "discard", done)
        check(cleared["guide"] is None and not cleared["events"], "drop guide data")
    print("Guided demo phases, guest denial and rejected labels PASS")


async def guided_dynet(hass, learn, entry, writer, wait_for_status):
    """A silent first action must not take the second action's feedback."""
    labels = ["ללא משוב", "אור במטבח"]
    with patch(
        "custom_components.amx_dynet.learning.monotonic", return_value=100.0
    ) as clock:
        await learn(entry, "start", await learn(entry), labels=labels)
        # First press window (3–7 s) is silent. Report in the second (9–13 s).
        clock.return_value += 10
        writer.write(DynetPacket.report_channel_level_packet(3, 5, 1, 1).msg)
        await writer.drain()
        live = await wait_for_status(lambda status: status["events"])
        check(live["guide"]["index"] == 1, "second action receives the report")
        clock.return_value += 6
        done = await learn(entry)
        first, second = done["guide"]["slots"]
        check(
            done["reason"] == "completed"
            and first["status"] == "missing"
            and not first["key"]
            and second["status"] == "unique"
            and second["key"] == "light 3 5"
            and second["name"] == labels[1],
            "missing first action leaves second suggestion aligned",
        )
        saved = await learn(
            entry,
            "save",
            done,
            origin="live",
            names={second["key"]: second["name"]},
            checklist=True,
        )
    await hass.async_block_till_done()
    check(
        saved == {"saved": 1}
        and entry.options["review"]["labels"] == labels
        and not entry.options["review"]["marks"]
        and entry.runtime_data.points["light 3 5"]
        == {"name": labels[1], "type": "value"}
        and hass.states.get("sensor.amx_dynet_dynet_light_3_5") is not None
        and hass.states.get("light.amx_dynet_dynet_light_3_5") is None,
        "guided save keeps the silent label on the checklist and creates only a sensor",
    )
    before = dict(entry.runtime_data.points)
    silent = await learn(entry, "start", await learn(entry), labels=["בדיקה שנייה"])
    stopped = await learn(entry, "stop", silent)
    await learn(entry, "save", stopped, origin="live", names={}, expect="invalid")
    result = await learn(
        entry, "save", stopped, origin="live", names={}, checklist=True
    )
    await hass.async_block_till_done()
    check(
        result == {"saved": 0}
        and entry.options["review"]["labels"] == labels + ["בדיקה שנייה"]
        and entry.runtime_data.points == before,
        "no signals saves only names",
    )
    print("Guided DyNet missing step, aligned feedback and read-only save PASS")


async def studio_import(hass, learn, entry, guest):
    """Distinct synthetic sources must never authorize or remap a panel."""
    text = """Input Status:Pushed [11001:1:7] - Channel 61
Input Status:Released [11001:1:7] - Channel 61
Input Status:Pushed [11001:1:7] - Channel 61
Input Status:Pushed [11001:1:7] - Channel 62
Input Status:Pushed [11001:1:7] - Channel 45
Level From [11001:1:7] - Level 4 Value 222
Input Status:Pushed [11002:1:7] - Channel 63
Input Status:Pushed [11001:1:8] - Channel 64
Unrecognized fixture line
"""
    revision = entry.modified_at.isoformat()
    before = dict(entry.options)
    idle = await learn(entry)
    check(not idle["available"], "no offline start")
    await learn(entry, "start", idle, expect="invalid")
    await learn(entry, "import", idle, text="Unrecognized", expect="no_events")
    imported = await learn(entry, "import", idle, text=text)
    check(
        imported["source"] == "studio"
        and imported["events"] == 7
        and imported["skipped"] == 1
        and set(imported["origins"]) == {"11001:7", "11002:7", "11001:8"},
        "distinct panel and system inventories",
    )
    origin = "11001:7"
    rows = {row["key"]: row for row in imported["origins"][origin]["rows"]}
    check(
        rows["channel 1 61"]["hits"] == 2
        and rows["channel 1 61"]["role"] == "button"
        and rows["level 1 4"]["role"] == "value"
        and rows["channel 1 45"]["existing"] == "חיווי אור"
        and {key for key, row in rows.items() if row["can_offer"]} == {"channel 1 45"},
        "only the existing indicator is eligible for a button proposal",
    )
    names = {"channel 1 61": "תאורה", "level 1 4": "עוצמה"}
    await learn(entry, "discard", idle, expect="stale")
    await learn(
        entry,
        "save",
        imported,
        ws=guest,
        origin=origin,
        names=names,
        expect="unauthorized",
    )
    await learn(entry, "save", imported, names=names, expect="invalid")
    for key in ("channel 1 63", "channel 1 64", "channel 1 99", "channel 1 45"):
        await learn(
            entry,
            "save",
            imported,
            origin=origin,
            names={**names, key: "בדיקה"},
            expect="invalid",
        )
    check(
        entry.options == before and entry.modified_at.isoformat() == revision,
        "invalid selection must be atomic",
    )
    saved = await learn(entry, "save", imported, origin=origin, names=names)
    await hass.async_block_till_done()
    check(saved == {"saved": 2}, "selected points only")
    check(
        entry.runtime_data.points
        == {
            **before["points"],
            "channel 1 61": {
                "name": "תאורה",
                "type": "indicator",
                "proposal": {"type": "button"},
            },
            "level 1 4": {"name": "עוצמה", "type": "value"},
        }
        and entry.options["review"] == before["review"]
        and entry.options["panel"] == entry.runtime_data.panel_id == 0
        and not hass.states.get("button.amx_dynet_amx_channel_1_61")
        and entry.runtime_data.offline
        and entry.runtime_data.writer is None,
        "Studio save preserves prior settings and grants no actions",
    )
    await learn(entry, revision=revision, expect="stale")
    await learn(entry, "save", imported, origin=origin, names=names, expect="stale")
    idle = await learn(entry)
    check(not idle["source"] and not idle["events"], "one-use import")
    saved_revision = entry.modified_at
    duplicate = await learn(entry, "import", idle, text=text)
    await learn(entry, "save", duplicate, origin=origin, names=names, expect="invalid")
    await learn(entry, "discard", duplicate)
    check(entry.modified_at == saved_revision, "duplicate import leaves options intact")
    print("Studio origins, atomic read-only save, stale revisions and duplicates PASS")

    # A separate explicit choice can propose an existing channel as a button.
    preview = await learn(entry, "import", await learn(entry), text=text)
    key = "channel 1 45"
    offer = {"offers": [key], "names": {}}
    await learn(
        entry, "save", preview, origin=origin, ws=guest, **offer, expect="unauthorized"
    )
    await learn(entry, "save", preview, origin="11002:7", **offer, expect="invalid")
    await learn(
        entry,
        "save",
        preview,
        origin=origin,
        offers=[key, key],
        names={},
        expect="invalid",
    )
    check(entry.modified_at == saved_revision, "rejected offers are atomic")
    result = await learn(
        entry, "save", preview, origin=origin, **offer, stage_devices=True
    )
    await hass.async_block_till_done()
    check(
        result == {"saved": 1, "staged": 0}
        and entry.runtime_data.points[key]
        == {**before["points"][key], "proposal": {"type": "button"}}
        and key not in entry.options["review"]["marks"]
        and hass.states.get("binary_sensor.amx_dynet_amx_channel_1_45") is not None
        and hass.states.get("button.amx_dynet_amx_channel_1_45") is None,
        "a proposal preserves the sensor, invalidates old marks and cannot activate a button",
    )
    again = await learn(entry, "import", await learn(entry), text=text)
    check(
        not any(row["can_offer"] for row in again["origins"][origin]["rows"]),
        "no new proposal for a channel with a pending proposal",
    )
    await learn(entry, "save", again, origin=origin, **offer, expect="invalid")
    await learn(entry, "discard", again)
    print("Studio existing-indicator offer, source isolation and repeat guard PASS")


async def webconsole_drafts(hass, learn, entry):
    """Group reviewed actions from one save. Old actions and false state stay out."""
    labels = [
        "סלון · מאוורר כיבוי",  # Its on command belongs to an earlier save.
        "סלון · תאורה הדלקה",
        "סלון · תאורה כיבוי",
        "סלון · מזגן קירור",
        "סלון · מזגן כיבוי",
        "TV On",
        "TV Off",
        "TV State",  # A push must never supply a feedback slot.
    ]
    text = "\n".join(f"PUSH[11001:2:7,{n}]" for n in range(63, 71))
    names = {f"channel 2 {n}": label for n, label in enumerate(labels, 63)}
    selection = {"origin": "11001:7", "names": names, "stage_devices": True}
    view = await learn(entry, "import", await learn(entry), text=text)
    before = entry.modified_at
    with patch("custom_components.amx_dynet.learn_api.MAX_DEVICES", 1):
        await learn(entry, "save", view, **selection, expect="device_limit")
    check(
        entry.modified_at == before
        and not entry.runtime_data.devices
        and names.keys().isdisjoint(entry.runtime_data.points),
        "exceeding the device cap rolls back the entire batch",
    )
    result = await learn(entry, "save", view, **selection)
    await hass.async_block_till_done()
    await learn(entry, "save", view, **selection, expect="stale")
    devices = entry.runtime_data.devices
    check(
        result == {"saved": 8, "staged": 2}
        and {d["kind"]: d["links"] for d in devices.values()}
        == {
            "light": {"on": "channel 2 64", "off": "channel 2 65"},
            "climate": {"cool": "channel 2 66", "off": "channel 2 67"},
        }
        and all(d["room"] == "סלון" and not d["enabled"] for d in devices.values())
        and all(p["type"] == "indicator" for p in entry.runtime_data.points.values()),
        "only complete same-save groups become locked drafts",
    )
    for uid, draft in devices.items():
        entity = hass.states.get(f"{draft['kind']}.amx_dynet_amx_{uid}")
        check(entity and entity.state == "unavailable", "draft controls are inactive")
    print(
        "WebConsole locked light and AC drafts, source boundaries and atomic cap PASS"
    )


async def webconsole_walk(hass, learn, setup, accepted):
    """Import iPad events, approve one address and press it from HA's own panel."""
    from custom_components.amx_dynet import icsp

    def master(op, data):
        raw = (
            icsp.HEADER.pack(2, 19 + len(data), 2, 0, 1, 11007, 1, 7, 0, 1, 15, 1, op)
            + data
        )
        return raw + bytes([sum(raw) % 256])

    entry = await setup("amx", host="192.168.1.8", panel="11007")
    reader, writer = await accepted.get()
    try:
        hello = master(0x97, pack(">HH", 0, 7) + bytes(26))
        writer.write(hello + hello + master(0x501, pack(">HH", 11007, 7)))
        for op in (0x97, 0x97, 0x90, 0x91, 0x92, 0x93, 0x94, 0x98, 0x581):
            check((await icsp.receive(reader)).opcode == op, "AMX fixture session")

        text = """09/13/2006 16:40:44.717 PUSH[11001:2:7,62]
09/13/2006 16:40:44.815 RELEASE[11001:2:7,62]
09/13/2006 16:40:44.717 PUSH[11001:2:7,62]
09/13/2006 16:40:45.003 CHON[11001:2:7,90]
09/13/2006 16:40:45.415 PUSH[11001:2:7,91] junk"""
        view = await learn(entry, "import", await learn(entry), text=text)
        key, button = "channel 2 62", "button.amx_dynet_amx_channel_2_62"
        check(
            view["events"] == 1
            and view["skipped"] == 3
            and view["origins"]["11001:7"]["rows"][0]["key"] == key,
            "WebConsole deduplication, output and malformed input filtering",
        )
        await learn(
            entry, "save", view, origin="11001:7", names={key: "סלון · מאוורר הדלקה"}
        )
        await hass.async_block_till_done()
        check(
            entry.runtime_data.points[key]["proposal"] == {"type": "button"}
            and entry.runtime_data.points[key]["type"] == "indicator"
            and not hass.states.get(button),
            "saved WebConsole actions require approval",
        )
        await webconsole_drafts(hass, learn, entry)
        options = hass.config_entries.options
        fid = (await options.async_init(entry.entry_id))["flow_id"]
        await options.async_configure(fid, {"next_step_id": "enable"})
        await options.async_configure(fid, {"signals": [key], "approve": True})
        await hass.async_block_till_done()
        check(hass.states.get(button) is not None, "approved button exists")
        try:
            await asyncio.wait_for(reader.read(1), 0.1)
        except TimeoutError:
            pass
        else:
            raise AssertionError("learning or approval sent a command")
        await hass.services.async_call(
            "button", "press", {"entity_id": button}, blocking=True
        )
        for op in (0x84, 0x85):
            frame = await icsp.receive(reader)
            check(
                frame.opcode == op and frame.data == pack(">4H", 11007, 2, 7, 62),
                "press and release use the assigned HA panel",
            )
    finally:
        check(await hass.config_entries.async_unload(entry.entry_id), "unload AMX")
        writer.close()
        await writer.wait_closed()
    print("WebConsole import, read-only save, approval and loopback HA button PASS")


async def live_walk(hass, learn, setup):
    """Feed actual HA hubs from AMX and DyNet peers confined to loopback."""
    accepted = asyncio.Queue()
    server = await asyncio.start_server(
        lambda r, w: accepted.put_nowait((r, w)), "127.0.0.1", 0
    )
    connect = asyncio.open_connection

    async def local_peer(host, port):
        check(
            (host, port) in (("192.168.1.8", 1319), ("192.168.1.9", 12345)),
            "fixture destination",
        )
        return await connect("127.0.0.1", server.sockets[0].getsockname()[1])

    async with server:
        with patch(
            "custom_components.amx_dynet.hub.asyncio.open_connection", local_peer
        ):
            await webconsole_walk(hass, learn, setup, accepted)
            dy = await setup("dynet", host="192.168.1.9")
            reader, writer = await accepted.get()

            async def wait_for_status(matches):
                async with asyncio.timeout(2):
                    while not matches(status := await learn(dy)):
                        await asyncio.sleep(0.01)
                    return status

            try:
                idle = await wait_for_status(lambda status: status["available"])
                live = await learn(dy, "start", idle)
                await learn(dy, "sample", live, expect="invalid")
                writer.write(DynetPacket.report_channel_level_packet(3, 2, 1, 1).msg)
                await writer.drain()
                live = await wait_for_status(lambda status: status["events"])
                check(live["recent"] == [["light 3 2"]], "received feedback")
                names = {"light 3 2": "בדיקה"}
                await learn(
                    dy, "save", live, origin="live", names=names, expect="invalid"
                )
                stopped = await learn(dy, "stop", live)
                await learn(
                    dy,
                    "save",
                    stopped,
                    origin="live",
                    names=names,
                    stage_devices=True,
                    expect="invalid",
                )
                await learn(
                    dy,
                    "save",
                    stopped,
                    origin="live",
                    names=names,
                    checklist=True,
                    expect="invalid",
                )
                await learn(dy, "save", stopped, origin="live", names=names)
                await hass.async_block_till_done()
                check(
                    dy.runtime_data.points
                    == {"light 3 2": {"type": "value", "name": "בדיקה"}},
                    "live signal saved only as sensor",
                )
                await guided_dynet(hass, learn, dy, writer, wait_for_status)
                await learn(dy, "start", await learn(dy))
                writer.write(DynetPacket.report_channel_level_packet(3, 4, 1, 1).msg)
                writer.write_eof()
                ended = await wait_for_status(lambda status: not status["active"])
                check(
                    ended["reason"] == "disconnected"
                    and ended["recent"] == [["light 3 4"]]
                    and not ended["available"],
                    "disconnect freezes the current session and preserves feedback",
                )
            finally:
                check(
                    await hass.config_entries.async_unload(dy.entry_id), "unload DyNet"
                )
                check(await reader.read() == b"", "learning wrote to controller")
                writer.close()
                await writer.wait_closed()
    print(
        "Live DyNet feedback, read-only mapping, disconnect and zero controller writes PASS"
    )


async def run(hass):
    from custom_components.amx_dynet import panel

    manager = hass.config_entries

    async def setup(mode, **data):
        menu = await manager.flow.async_init(DOMAIN, context={"source": "user"})
        result = await manager.flow.async_configure(
            menu["flow_id"], {"next_step_id": mode}
        )
        if mode == "amx" or data:
            result = await manager.flow.async_configure(result["flow_id"], data)
        check(result["type"] == "create_entry", "entry create")
        await hass.async_block_till_done()
        entry = result["result"]
        check(entry.state.name == "LOADED", "loading entry " + entry.state.name)
        return entry

    entry = await setup("demo")
    check(frontend.async_panel_exists(hass, PATH), "registered sidebar")
    print("sidebar registered")
    counter = 0

    async def rpc(ws, type="amx_dynet/review", *, expect=None, **params):
        nonlocal counter
        counter += 1
        await ws.send_json({"id": counter, "type": type, **params})
        msg = await ws.receive_json()
        check(msg.get("id") == counter, "wrong response ID")
        code = msg.get("error", {}).get("code")
        check(code == expect, f"{type}: expected {expect}, got {code}")
        check(msg["success"] == (expect is None), "result status")
        return msg.get("result")

    async with aiohttp.ClientSession(
        base_url=BASE,
        cookie_jar=aiohttp.DummyCookieJar(),
        timeout=aiohttp.ClientTimeout(total=5),
    ) as session:
        admin = await login(hass, session, GROUP_ID_ADMIN)
        guest = await login(hass, session, GROUP_ID_READ_ONLY)

        async def learn(
            target, action="status", previous=None, *, ws=admin, revision=None, **params
        ):
            if previous is not None:
                params["ticket"] = previous["ticket"]
            return await rpc(
                ws,
                f"{DOMAIN}/learn",
                entry_id=target.entry_id,
                revision=revision or target.modified_at.isoformat(),
                action=action,
                **params,
            )

        try:
            panels = await rpc(admin, "get_panels")
            p = panels[PATH]
            check(p["require_admin"], "admin sidebar")
            check(PATH not in await rpc(guest, "get_panels"), "guest panel hidden")
            print("websocket login & get_panels admin-only PASS")
            cfg = p["config"]["_panel_custom"]
            check(
                cfg["name"] == panel.PANEL
                and cfg["module_url"].startswith(panel.MODULE),
                "module metadata",
            )
            for url, filename in (
                (cfg["module_url"], "panel.js"),
                ("/amx_dynet_panel/walk.js", "walk.js"),
            ):
                async with session.get(url, allow_redirects=False) as response:
                    check(response.status == 200, f"{filename} {response.status}")
                    body = await response.read()
                    check(
                        body
                        and body
                        == Path(panel.__file__).with_name(filename).read_bytes()
                        and response.content_type
                        in ("application/javascript", "text/javascript"),
                        f"{filename} module served",
                    )
                    print("module fetch", filename, response.status, len(body))
            await demo_walk(learn, entry, guest)
            await guided_demo(learn, entry, guest)
            await rpc(guest, expect="unauthorized")
            snapshot = (await rpc(admin))["current"]
            check(
                snapshot["entry_id"] == entry.entry_id and snapshot["mode"] == "demo",
                "demo snapshot",
            )
            check(
                len(snapshot["rows"])
                == len(entry.runtime_data.points) + len(entry.runtime_data.devices),
                "all points",
            )
            print("demo rows", len(snapshot["rows"]))
            row = next(
                i
                for i in snapshot["rows"]
                if i["can_verify"] and i["scope"] == "feedback"
            )
            key = row["key"]
            check(
                row["entity"] is not None
                and hass.states.get(row["entity"]) is not None,
                "entity registered",
            )
            current = {"entry_id": entry.entry_id, "revision": snapshot["revision"]}
            mark = {"action": "mark", "key": key, "mark": "ok"}
            await rpc(guest, edit=mark, **current, expect="unauthorized")
            check("review" not in entry.options, "guest change")
            print("guest read/write access denied")
            check((await rpc(admin, edit=mark, **current))["saved"], "mark accepted")
            check(entry.options["review"]["marks"] == {key: "ok"}, "stored mark")
            await rpc(
                admin, edit={**mark, "mark": "pending"}, **current, expect="stale"
            )
            print("stale write denied")

            async def fresh():
                data = (await rpc(admin, entry_id=entry.entry_id))["current"]
                current["revision"] = data["revision"]
                return data

            data = await fresh()
            check(
                next(i for i in data["rows"] if i["key"] == key)["mark"] == "ok",
                "fresh marker",
            )
            await rpc(
                admin,
                edit={**mark, "key": "channel 1 999"},
                **current,
                expect="invalid",
            )
            await rpc(
                admin, edit={"action": "add", "labels": ["תאורת בדיקה"]}, **current
            )
            data = await fresh()
            check(data["expected"][0]["name"] == "תאורת בדיקה", "new label")
            await rpc(
                admin,
                edit={"action": "link", "name": "תאורת בדיקה", "key": key},
                **current,
            )
            data = await fresh()
            check(data["expected"][0]["key"] == key, "explicit association")
            await rpc(
                admin, edit={"action": "add", "labels": ["תריס", "מזגן"]}, **current
            )
            data = await fresh()
            assert all(row["suggested"] for row in data["expected"][1:])
            await rpc(
                admin, edit={"action": "match", "labels": ["מזגן", "תריס"]}, **current
            )
            data = await fresh()
            assert all(row["key"] and not row["suggested"] for row in data["expected"])
            assert entry.options["review"]["marks"] == {key: "ok"}
            print("admin edit, verify marker, Hebrew labels, link and match PASS")
            extra = await setup("amx")
            check(len((await rpc(admin))["entries"]) == 2, "two entries")
            check(
                extra.runtime_data.offline and extra.runtime_data.writer is None,
                "offline entry",
            )
            # Only synthetic, offline observation data in this disposable HA.
            extra.runtime_data.seen["channel 1 45"] = 3

            async def offline_snapshot():
                snap = (await rpc(admin, entry_id=extra.entry_id))["current"]
                return snap, {"entry_id": extra.entry_id, "revision": snap["revision"]}

            offline, edit_ref = await offline_snapshot()
            check(
                offline["rows"][0]["scope"] == "observed"
                and offline["rows"][0]["seen"] == 3,
                "observed row",
            )
            adopt = {"action": "adopt", "key": "channel 1 45", "name": "חיווי אור"}
            await rpc(
                admin,
                edit={**adopt, "key": "channel 1 46"},
                **edit_ref,
                expect="invalid",
            )
            await rpc(admin, edit=adopt, **edit_ref)
            await hass.async_block_till_done()
            check(
                extra.options["points"]
                == {"channel 1 45": {"type": "indicator", "name": "חיווי אור"}},
                "adopt read-only",
            )
            offline, edit_ref = await offline_snapshot()
            check(
                offline["rows"][0]["scope"] == "feedback"
                and not offline["rows"][0]["can_verify"],
                "offline feedback",
            )
            await rpc(
                admin,
                edit={**mark, "key": "channel 1 45"},
                **edit_ref,
                expect="invalid",
            )
            await rpc(
                admin, edit={**mark, "key": "channel 1 45", "mark": "issue"}, **edit_ref
            )
            check(
                extra.runtime_data.writer is None and extra.runtime_data.offline,
                "offline remains disconnected",
            )
            print("offline adopt => feedback only, cannot mark ok, issue marked PASS")
            await studio_import(hass, learn, extra, guest)
            await live_walk(hass, learn, setup)
            check(await manager.async_unload(entry.entry_id), "unload first")
            check(PATH in await rpc(admin, "get_panels"), "sidebar until final unload")
            check(await manager.async_unload(extra.entry_id), "unload final")
            check(PATH not in await rpc(admin, "get_panels"), "sidebar removed")
            check((await rpc(admin))["current"] is None, "no stale data")
            check(await manager.async_setup(entry.entry_id), "reload demo")
            await hass.async_block_till_done()
            check(PATH in await rpc(admin, "get_panels"), "restored sidebar")
            check((await fresh())["expected"][0]["key"] == key, "preserved labels")
            check(await manager.async_unload(entry.entry_id), "unload demo")
            print("shared panel lifecycle & persisted label PASS")
        finally:
            await admin.close()
            await guest.close()


async def main():
    logging.disable(logging.WARNING)
    print("Testing", __version__)
    with tempfile.TemporaryDirectory() as folder:
        hass = HomeAssistant(folder)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        check(
            await bootstrap.async_from_config_dict(
                {
                    "homeassistant": {"time_zone": "UTC"},
                    "http": {
                        "server_host": "127.0.0.1",
                        "server_port": 17384,
                        "ip_ban_enabled": False,
                    },
                    "config": {},
                    "websocket_api": {},
                    "frontend": {},
                },
                hass,
            ),
            "bootstrap",
        )
        await hass.async_start()
        try:
            async with asyncio.timeout(25):
                await run(hass)
        finally:
            await hass.async_stop(force=True)


try:
    asyncio.run(main())
except Exception as exc:
    print(
        "FAIL",
        type(exc).__name__,
        str(exc) if isinstance(exc, (AssertionError, KeyError)) else "",
    )
    for frame in traceback.extract_tb(exc.__traceback__):
        print(frame.filename.split("/")[-1], frame.name, frame.lineno)
    sys.exit(1)
