"""Check the admin-only sidebar and its API on loopback with a temporary HA installation."""

import asyncio
import aiohttp
import tempfile
import traceback
import logging
from pathlib import Path
import sys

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


async def run(hass):
    from custom_components.amx_dynet import panel

    manager = hass.config_entries

    async def setup(mode):
        menu = await manager.flow.async_init(DOMAIN, context={"source": "user"})
        result = await manager.flow.async_configure(
            menu["flow_id"], {"next_step_id": mode}
        )
        if mode == "amx":
            result = await manager.flow.async_configure(result["flow_id"], {})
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
            async with session.get(
                cfg["module_url"], allow_redirects=False
            ) as response:
                check(response.status == 200, f"module {response.status}")
                body = await response.read()
                check(
                    body == Path(panel.__file__).with_name("panel.js").read_bytes(),
                    "module served",
                )
                print("module fetch", response.status, response.content_type, len(body))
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
