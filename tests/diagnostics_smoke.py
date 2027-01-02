"""Live WebConsole diagnostics via an isolated HA and a loopback XML fixture."""

import asyncio
from http.client import HTTPConnection
import json
import sys
import tempfile
from unittest.mock import patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant import bootstrap, loader
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY
from homeassistant.const import __version__
from homeassistant.core import HomeAssistant

DOMAIN = "amx_dynet"
BASE = "http://127.0.0.1:18296"
ORIGIN = "11001:7"
INTERVAL = 0.1
NAMES = {"channel 2 61": "סלון · תאורה הדלקה", "channel 2 62": "סלון · תאורה כיבוי"}


class Console:
    def __init__(self):
        self.polls = 0
        self.fault = None
        self.restricted = False
        self.unexpected = []
        self.lines = []
        self.add("PUSH[11001:2:7,90]", "RELEASE[11001:2:7,90]")

    def add(self, *messages):
        for msg in messages:
            self.lines.append(f"09/13/2006 16:40:44.{700 + len(self.lines)} {msg}")

    async def request(self, request):
        if request.method == "GET" and not request.can_read_body:
            if request.raw_path == "/web/devices/system-diagnosticMessages.xml":
                self.polls += 1
                if self.fault in (401, 403):
                    return web.Response(status=self.fault)
                if self.fault == "disconnect":
                    request.transport.abort()
                    return web.Response()
                if self.fault == "empty":
                    return web.Response(text="", content_type="text/xml")
                if self.fault == "login":
                    return web.Response(
                        text="<html>Sign in</html>", content_type="text/html"
                    )
                rows = "".join(f"<d>{line}</d>" for line in self.lines)
                return web.Response(
                    text=f"<system-diagnosticMessages>{rows}</system-diagnosticMessages>",
                    content_type="text/xml",
                )
            query = request.query
            if self.restricted and query.get("action") == "status":
                return web.Response(status=403)
            if (
                request.path == "/web/devices/control.xml"
                and query.getall("action", []) == ["status"]
                and query.get("deviceNumber") == "11001"
                and query.get("systemNumber") == "7"
                and query.get("portNumber") == "2"
                and query.get("channel") in ("61", "62")
                and not any(query.get(k) for k in ("command", "string", "levelValue"))
            ):
                return web.Response(
                    text=(
                        "<control><system><number>7</number></system>"
                        "<device><number>11001</number></device>"
                        "<port><number>2</number></port>"
                        f"<channels><channel><number>{query['channel']}</number>"
                        "<inputChannelStatus>0</inputChannelStatus>"
                        "<outputChannelStatus>0</outputChannelStatus>"
                        "<feedbackChannelStatus>0</feedbackChannelStatus>"
                        "</channel></channels></control>"
                    ),
                    content_type="text/xml",
                )
        self.unexpected.append(
            (request.method, request.path, request.query.get("action"))
        )
        raise web.HTTPBadRequest()


async def setup(hass, console):
    initial = list(hass.config_entries.async_entries(DOMAIN))
    flow = hass.config_entries.flow
    menu = await flow.async_init(DOMAIN, context={"source": "user"})
    form = await flow.async_configure(menu["flow_id"], {"next_step_id": "webconsole"})
    fid = form["flow_id"]
    form = await flow.async_configure(fid, {"host": "192.168.1.8:8080"})
    assert form["step_id"] == "web_pair" and console.polls == 1
    form = await flow.async_configure(fid, {})
    assert form["errors"] == {"base": "web_no_press"}, form
    console.add("PUSH[11002:2:7,90]", "PUSH[11001:2:7,61]")
    form = await flow.async_configure(fid, {})
    assert form["errors"] == {"base": "web_multiple"}, form
    console.add("PUSH[11001:2:7,62]", "RELEASE[11001:2:7,62]")
    form = await flow.async_configure(fid, {})
    assert form["step_id"] == "web_confirm" and form["description_placeholders"] == {
        "address": "11001:2:7",
        "channel": "62",
    }, form
    assert hass.config_entries.async_entries(DOMAIN) == initial
    result = await flow.async_configure(fid, {})
    if console.restricted:
        assert result["step_id"] == "web_readonly" and result["errors"] == {
            "base": "web_auth"
        }, result
        result = await flow.async_configure(fid, {})
    assert console.polls == 4 and not console.unexpected
    console.polls = 0
    print("PASS IP only, old rows and ambiguous input rejected, new lamp confirmed")
    assert result["type"] == "create_entry", result
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.state.name == "LOADED", entry.state
    assert (
        entry.data["probe"] == "channel 2 62"
        and entry.data["device"] == 11001
        and entry.data["system"] == 7
    )
    assert "PUSH" not in str(entry.data) and "RELEASE" not in str(entry.data)
    if console.restricted:
        assert (
            entry.runtime_data.status == "diagnostics_only"
            and entry.runtime_data.task is None
        )
        return entry
    async with asyncio.timeout(5):
        while entry.runtime_data.status != "ready":
            await asyncio.sleep(0.02)
    return entry


async def login(hass, session, group):
    user = await hass.auth.async_create_user(
        "Fixture " + group, group_ids=[group], local_only=True
    )
    refresh = await hass.auth.async_create_refresh_token(user, client_id=BASE)
    ws = await session.ws_connect("/api/websocket")
    assert (await ws.receive_json())["type"] == "auth_required"
    await ws.send_json(
        {"type": "auth", "access_token": hass.auth.async_create_access_token(refresh)}
    )
    assert (await ws.receive_json())["type"] == "auth_ok"
    return ws


def check_clean(data):
    text = json.dumps(data)
    for raw in ("DIAGNOSTICS_FIXTURE", "09/13/2006", "16:40:44.", "PUSH[", "RELEASE["):
        assert raw not in text, "Unexpected raw notification in HA"


async def exercise(hass, console, entry, admin, guest):
    msg_id = 0

    async def learn(action="status", previous=None, *, ws=admin, error=None, **data):
        nonlocal msg_id
        msg_id += 1
        if previous is not None:
            data["ticket"] = previous["ticket"]
        await ws.send_json(
            {
                "id": msg_id,
                "type": f"{DOMAIN}/learn",
                "entry_id": entry.entry_id,
                "revision": entry.modified_at.isoformat(),
                "action": action,
                **data,
            }
        )
        reply = await ws.receive_json()
        check_clean(reply)
        assert reply["id"] == msg_id and reply["success"] == (error is None), reply
        assert reply.get("error", {}).get("code") == error, reply
        return reply.get("result")

    async def wait_for(ticket, phase, *, polls=0):
        async with asyncio.timeout(4):
            while True:
                state = await learn()
                assert state["ticket"] == ticket and state["source"] == "studio"
                info = state["diagnostics"]
                if info["phase"] == phase and info["polls"] >= polls:
                    return state
                assert info["phase"] != "done", state
                await asyncio.sleep(0.02)

    idle = await learn()
    await learn("diagnostics", idle, ws=guest, error="unauthorized")
    assert not console.polls
    start = await learn("diagnostics", idle)
    await learn("diagnostics", idle, error="stale")
    baseline = await wait_for(start["ticket"], "recording", polls=1)
    assert baseline["active"] and baseline["events"] == 0 and console.polls >= 1
    assert entry.runtime_data.capturing and not baseline["diagnostics"]["last"]
    await learn(ws=guest, error="unauthorized")
    await learn("stop", baseline, ws=guest, error="unauthorized")
    await learn("discard", baseline, error="invalid")
    print("PASS admin-only diagnostics, baseline excluded and stale session blocked")

    console.add(
        "PUSH[11002:2:7,97]",
        "PUSH[11001:2:8,96]",
        "CHON[11001:2:7,95]",
        "STRING FROM DIAGNOSTICS_FIXTURE PUSH[11001:2:7,94]",
        "PUSH[11001:2:7,61]",
        "PUSH[11001:2:7,61]",
    )
    first = await wait_for(start["ticket"], "recording", polls=console.polls + 1)
    assert first["events"] == 1 and set(first["origins"]) == {ORIGIN}, first
    assert first["origins"][ORIGIN]["rows"][0]["key"] == "channel 2 61"
    await learn("save", first, origin=ORIGIN, names=NAMES, error="invalid")
    console.add("RELEASE[11001:2:7,61]", "PUSH[11001:2:7,61]", "RELEASE[11001:2:7,61]")
    again = await wait_for(start["ticket"], "recording", polls=console.polls + 2)
    assert again["events"] == 2, again
    assert not entry.runtime_data.points and not entry.runtime_data.devices
    print("PASS source and direction filters, overlapping snapshots and held presses")

    # The last button can arrive after the previous poll but before Stop.
    console.add("PUSH[11001:2:7,62]", "RELEASE[11001:2:7,62]")
    before = console.polls
    stopping = await learn("stop", again)
    done = await wait_for(stopping["ticket"], "done")
    assert console.polls > before and not done["active"]
    assert done["diagnostics"]["reason"] == "stopped" and done["events"] == 3, done
    assert not entry.runtime_data.capturing and done["skipped"] > 0
    assert done["diagnostics"]["last"] == [
        "channel 2 61",
        "channel 2 61",
        "channel 2 62",
    ]
    assert set(done["origins"]) == {ORIGIN}
    rows = done["origins"][ORIGIN]["rows"]
    assert [(r["key"], r["role"], r["hits"]) for r in rows] == [
        ("channel 2 61", "button", 2),
        ("channel 2 62", "button", 1),
    ], rows
    chosen = {"origin": ORIGIN, "names": NAMES, "stage_devices": True}
    await learn("save", done, ws=guest, error="unauthorized", **chosen)
    result = await learn("save", done, **chosen)
    assert result == {"saved": 2, "staged": 1}, result
    await hass.async_block_till_done()
    await learn("save", done, error="stale", **chosen)
    hub = entry.runtime_data
    assert set(hub.points) == set(NAMES)
    for key, item in hub.points.items():
        assert item["type"] == "indicator" and item["proposal"] == {"type": "button"}
        assert item["name"] == NAMES[key]
        assert not hass.states.get("button.amx_dynet_amx_" + key.replace(" ", "_"))
    (uid,) = hub.devices
    d = hub.devices[uid]
    assert d["kind"] == "light" and d["room"] == "סלון" and not d["enabled"]
    assert d["links"] == {"on": "channel 2 61", "off": "channel 2 62"}
    assert hass.states.get(f"light.amx_dynet_amx_{uid}").state == "unavailable"
    check_clean(dict(entry.options))
    print("PASS final read, private preview, locked proposals and disabled light")

    if console.restricted:
        manager = hass.config_entries.options
        menu = await manager.async_init(entry.entry_id)
        assert (
            "enable" not in menu["menu_options"]
            and "web_enable" in menu["menu_options"]
        )
        fid = menu["flow_id"]
        form = await manager.async_configure(fid, {"next_step_id": "web_enable"})
        assert form["step_id"] == "web_enable"
        form = await manager.async_configure(fid, {})
        assert (
            form["errors"] == {"base": "web_auth"}
            and entry.runtime_data.diagnostics_only
        )
        console.restricted = False
        form = await manager.async_configure(fid, {})
        assert form["type"] == "create_entry", form
        await hass.async_block_till_done()
        hub = entry.runtime_data
        async with asyncio.timeout(5):
            while hub.status != "ready":
                await asyncio.sleep(0.02)
        assert not hub.diagnostics_only and not hub.devices[uid]["enabled"]
        assert hub.points["channel 2 61"]["type"] == "indicator"
        print(
            "PASS learning-only mode and later read verification preserved locked drafts"
        )
    saved = entry.modified_at
    idle = await learn()
    for fault, reason in (
        (401, "web_auth"),
        (403, "web_auth"),
        ("login", "invalid_response"),
        ("empty", "invalid_response"),
        ("disconnect", "cannot_connect"),
    ):
        console.fault = fault
        before = console.polls
        start = await learn("diagnostics", idle)
        failed = await wait_for(start["ticket"], "done")
        assert not failed["active"] and failed["diagnostics"]["reason"] == reason, (
            failed
        )
        assert not failed["events"] and not hub.capturing
        assert console.polls == before + 1
        idle = await learn("discard", failed)
        assert not idle["active"] and not idle["source"]
        assert entry.modified_at == saved
    console.fault = None
    print("PASS access denied, sign-in HTML, missing XML, connection loss and discard")
    # Exercise the time and size bounds without a 20-minute wait.
    with patch("custom_components.amx_dynet.live_diagnostics.DURATION", 0.15):
        start = await learn("diagnostics", idle)
        end = await wait_for(start["ticket"], "done")
        assert end["diagnostics"]["reason"] == "timeout" and not hub.capturing
        idle = await learn("discard", end)
    with patch("custom_components.amx_dynet.live_diagnostics.MAX_POINTS", 1):
        start = await learn("diagnostics", idle)
        await wait_for(start["ticket"], "recording")
        console.add("PUSH[11001:2:7,72]", "PUSH[11001:2:7,73]")
        end = await wait_for(start["ticket"], "done")
        assert end["events"] == 1 and end["diagnostics"]["reason"] == "limit"
        idle = await learn("discard", end)
    print("PASS session time and size limits")
    start = await learn("diagnostics", idle)
    await wait_for(start["ticket"], "recording", polls=1)
    assert await hass.config_entries.async_unload(entry.entry_id)
    final = console.polls
    await asyncio.sleep(3 * INTERVAL)
    assert not hub.capturing and console.polls == final, (
        "Polling continued after unload"
    )
    print("PASS unloading an active session")


async def run(hass):
    console = Console()
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", console.request)
    async with (
        TestServer(app, host="127.0.0.1") as server,
        aiohttp.ClientSession(
            base_url=BASE, cookie_jar=aiohttp.DummyCookieJar()
        ) as session,
    ):

        def local(host, port, *, timeout):
            assert (host, port) == ("192.168.1.8", 8080)
            return HTTPConnection(server.host, server.port, timeout=timeout)

        with (
            patch("custom_components.amx_dynet.webconsole.HTTPConnection", local),
            patch("custom_components.amx_dynet.live_diagnostics.INTERVAL", INTERVAL),
            patch("asyncio.open_connection", side_effect=AssertionError("ICSP")) as tcp,
        ):
            console.restricted = True
            entry = await setup(hass, console)
            admin = await login(hass, session, GROUP_ID_ADMIN)
            guest = await login(hass, session, GROUP_ID_READ_ONLY)
            try:
                await exercise(hass, console, entry, admin, guest)
            finally:
                await admin.close()
                await guest.close()
                if entry.state.name == "LOADED":
                    await hass.config_entries.async_unload(entry.entry_id)
            tcp.assert_not_called()
            assert not console.unexpected, console.unexpected


async def main():
    with tempfile.TemporaryDirectory() as folder:
        hass = HomeAssistant(folder)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        assert await bootstrap.async_from_config_dict(
            {
                "homeassistant": {"time_zone": "UTC"},
                "http": {"server_host": "127.0.0.1", "server_port": 18296},
                "config": {},
                "websocket_api": {},
                "frontend": {},
            },
            hass,
        )
        await hass.async_start()
        try:
            async with asyncio.timeout(30):
                await run(hass)
            print("PASS read-only WebConsole capture on HA", __version__)
        finally:
            await hass.async_stop(force=True)


def loopback_only(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple):
        if args[1][0] not in ("127.0.0.1", "::1"):
            raise PermissionError("Only loopback connections allowed")


if __name__ == "__main__":
    sys.addaudithook(loopback_only)
    asyncio.run(main())
