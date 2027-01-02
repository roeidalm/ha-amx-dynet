"""Exercise the WebConsole flow and HA services against a loopback-only peer."""

import asyncio
from copy import deepcopy
from http.client import HTTPConnection
import sys
import tempfile
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant import bootstrap, loader
from homeassistant.const import __version__
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

DOMAIN = "amx_dynet"
SETTINGS = {"host": "192.168.1.8:8080", "address": "PUSH[11001:2:7,62]", "https": False}


class Console:
    """The fixture never talks to a controller, including on invalid requests."""

    def __init__(self):
        self.fault = None
        self.calls = []

    async def request(self, request):
        query = request.query
        channel = query.get("channel")
        action = query.get("action")
        self.calls.append((action, channel))
        expected = {
            "systemNumber": "7",
            "deviceNumber": "11001",
            "portNumber": "2",
            "method": "emulate",
            "channel": channel,
            "level": "",
            "levelValue": "",
            "command": "",
            "string": "",
            "from": "system-controlEmulate",
            "action": action,
        }
        if (
            request.method != "GET"
            or request.path != "/web/devices/control.xml"
            or "Authorization" in request.headers
            or "Cookie" in request.headers
            or len(query) != len(expected)
            or dict(query) != expected
            or channel not in ("61", "62", "63", "71", "72")
            or action not in ("status", "channelPush", "channelRelease")
        ):
            self.calls[-1] = ("unexpected", channel)
            raise web.HTTPBadRequest()
        if action != "status":
            return web.Response(text="<control/>", content_type="text/xml")
        if self.fault in (401, 403):
            return web.Response(status=self.fault)
        if self.fault == "login":
            return web.Response(text="<html>Sign in</html>", content_type="text/html")
        feedback = "" if self.fault == "missing" else "0"
        device = 11002 if self.fault == "device" else 11001
        return web.Response(
            text=(
                "<control><system><number>7</number></system>"
                f"<device><number>{device}</number></device>"
                "<port><number>2</number></port>"
                f"<channels><channel><number>{channel}</number>"
                "<inputChannelStatus>0</inputChannelStatus>"
                "<outputChannelStatus>0</outputChannelStatus>"
                f"<feedbackChannelStatus>{feedback}</feedbackChannelStatus>"
                "</channel></channels></control>"
            ),
            content_type="text/xml",
        )


async def setup(hass, console):
    manager = hass.config_entries
    menu = await manager.flow.async_init(DOMAIN, context={"source": "user"})
    assert "webconsole" in menu["menu_options"], menu
    form = await manager.flow.async_configure(
        menu["flow_id"], {"next_step_id": "webconsole"}
    )
    assert form["step_id"] == "webconsole", form
    for row in (
        "not an input",
        "RELEASE[11001:2:7,62]",
        "PUSH[11001:2:7,62]\nPUSH[11001:2:7,61]",
    ):
        form = await manager.flow.async_configure(
            form["flow_id"], {**SETTINGS, "address": row}
        )
        assert form["errors"] == {"address": "invalid_push"} and not console.calls
    from custom_components.amx_dynet.webconsole import WebError

    with patch(
        "custom_components.amx_dynet.webconsole.status",
        side_effect=[WebError("web_basic"), WebError("web_auth")],
    ):
        menu = await manager.flow.async_init(DOMAIN, context={"source": "user"})
        secure = await manager.flow.async_configure(
            menu["flow_id"], {"next_step_id": "webconsole"}
        )
        secure = await manager.flow.async_configure(
            secure["flow_id"], {**SETTINGS, "https": True}
        )
        assert secure["step_id"] == "web_login"
        secure = await manager.flow.async_configure(
            secure["flow_id"], {"username": "example", "password": "fixture"}
        )
        assert secure["errors"] == {"base": "web_auth"}
        manager.flow.async_abort(secure["flow_id"])
    for fault, error in (
        (401, "web_auth"),
        (403, "web_auth"),
        ("login", "invalid_response"),
        ("device", "invalid_response"),
    ):
        console.fault = fault
        form = await manager.flow.async_configure(form["flow_id"], dict(SETTINGS))
        assert form["type"] == "form" and form["errors"].get("base") == error, form
        assert not manager.async_entries(DOMAIN)
        assert console.calls == [("status", "62")], console.calls
        console.calls.clear()

    console.fault = None
    result = await manager.flow.async_configure(form["flow_id"], dict(SETTINGS))
    assert result["type"] == "create_entry", result
    await hass.async_block_till_done()
    entry = result["result"]
    await check_ready(entry, console)
    print("PASS login, authorization and target checks, read-only setup")
    return entry


async def check_ready(entry, console):
    assert entry.state.name == "LOADED", entry.state
    assert entry.data["mode"] == "amx" and entry.data["transport"] == "webconsole"
    assert entry.data["device"] == 11001 and entry.data["system"] == 7
    assert entry.options["panel"] == entry.runtime_data.panel_id == 0
    assert entry.runtime_data.panel is None and not entry.runtime_data.offline
    async with asyncio.timeout(5):
        while entry.runtime_data.status != "ready":
            await asyncio.sleep(0.02)
    assert entry.runtime_data.values["channel 2 62"] is False
    assert console.calls and set(console.calls) == {("status", "62")}, console.calls


def options_for(hass, entry):
    options = hass.config_entries.options

    async def configure(steps, *rows):
        form = await options.async_init(entry.entry_id)
        for step in steps:
            assert step in form["menu_options"], form
            form = await options.async_configure(
                form["flow_id"], {"next_step_id": step}
            )
        for row in rows:
            assert form["type"] == "form", form
            form = await options.async_configure(form["flow_id"], row)
        assert form["type"] == "create_entry", form
        await hass.async_block_till_done()

    return configure


async def attach_plan(hass, console):
    """Attach a preplanned light in place, retaining both approval barriers."""
    manager = hass.config_entries
    assert not manager.async_entries(DOMAIN)
    console.calls.clear()
    menu = await manager.flow.async_init(DOMAIN, context={"source": "user"})
    form = await manager.flow.async_configure(menu["flow_id"], {"next_step_id": "amx"})
    result = await manager.flow.async_configure(form["flow_id"], {})
    assert result["type"] == "create_entry", result
    await hass.async_block_till_done()
    plan = result["result"]
    configure = options_for(hass, plan)
    links = {"on": "channel 2 61", "off": "channel 2 62"}
    for slot, key in links.items():
        await configure(
            ["select"], {"signal": key}, {"name": f"Lamp {slot}", "role": "button"}
        )
    await configure(
        ["devices", "add_device"],
        {"kind": "light", "name": "מנורה", "room": "מטבח"},
        links,
    )
    assert plan.runtime_data.offline and not console.calls
    points = deepcopy(plan.options["points"])
    devices = deepcopy(plan.options["devices"])
    (uid,) = devices
    assert devices[uid]["links"] == links and not devices[uid]["enabled"]
    assert set(points) == set(links.values())
    assert all(
        p["type"] == "indicator" and p["proposal"] == {"type": "button"}
        for p in points.values()
    )

    await configure(["webconsole"], dict(SETTINGS))
    assert manager.async_entries(DOMAIN) == [plan]
    await check_ready(plan, console)
    hub = plan.runtime_data
    assert hub.points == plan.options["points"] == points
    assert hub.devices == plan.options["devices"] == devices
    assert hass.states.get(f"light.amx_dynet_amx_{uid}").state == "unavailable"
    assert not hub.device_ready(uid)
    for action, args in (
        (hub.control, (links["on"],)),
        (hub.device_control, (uid, "on")),
    ):
        try:
            await action(*args)
        except HomeAssistantError:
            pass
        else:
            raise AssertionError("Attaching enabled an unapproved action")
    assert set(console.calls) == {("status", "62")}, console.calls
    menu = await manager.options.async_init(plan.entry_id)
    assert "enable" in menu["menu_options"]
    assert not {"panel", "connect", "webconsole"}.intersection(menu["menu_options"])
    manager.options.async_abort(menu["flow_id"])
    print(
        "PASS offline plan attached in place, feedback live, approvals still required"
    )


async def exercise(hass, console, entry):
    configure = options_for(hass, entry)

    async def add(kind, name, links):
        for slot, key in links.items():
            await configure(
                ["select"],
                {"signal": key},
                {"name": f"{name} {slot}", "role": "button", "approve": True},
            )
        await configure(
            ["devices", "add_device"],
            {"kind": kind, "name": name, "room": "Kitchen"},
            {**links, "approve": True},
        )
        devices = entry.runtime_data.devices
        (uid,) = [uid for uid, item in devices.items() if item["kind"] == kind]
        assert devices[uid]["links"] == links and devices[uid]["enabled"]
        entity = f"{kind}.amx_dynet_amx_{uid}"
        assert hass.states.get(entity).state != "unavailable"
        return entity

    async def invoke(entity, service, **kwargs):
        await hass.services.async_call(
            entity.split(".")[0],
            service,
            {"entity_id": entity, **kwargs},
            blocking=True,
        )
        await hass.async_block_till_done()

    lamp = await add("light", "Ceiling", {"on": "channel 2 61", "off": "channel 2 62"})
    ac = await add("climate", "AC", {"cool": "channel 2 71", "off": "channel 2 72"})
    assert set(hass.states.get(ac).attributes["hvac_modes"]) == {"off", "cool"}
    assert all(action == "status" for action, _ in console.calls), console.calls
    from custom_components.amx_dynet.live_diagnostics import LiveDiagnostics

    capture = LiveDiagnostics(entry.runtime_data)
    with patch("custom_components.amx_dynet.diagnostic_feed.fetch", return_value=[]):
        capture.start()
        try:
            await invoke(lamp, "turn_on")
        except HomeAssistantError:
            pass
        else:
            raise AssertionError("Command accepted during capture")
        assert all(action == "status" for action, _ in console.calls)
        capture.stop()
        await capture.task
    print("PASS control blocked during live capture")
    for entity, service, args, channel in (
        (lamp, "turn_on", {}, "61"),
        (lamp, "turn_off", {}, "62"),
        (ac, "set_hvac_mode", {"hvac_mode": "cool"}, "71"),
        (ac, "turn_off", {}, "72"),
    ):
        console.calls.clear()
        await invoke(entity, service, **args)
        assert console.calls[0] == ("status", channel), console.calls
        assert [c for c in console.calls if c[0] != "status"] == [
            ("channelPush", channel),
            ("channelRelease", channel),
        ], console.calls
        # A successful control request is not feedback about the appliance.
        assert hass.states.get(entity).state == "unknown"
    print("PASS four HA services with one ordered push and release each")

    assert entry.runtime_data._web_keys() == ["channel 2 62"]
    console.fault = "missing"
    console.calls.clear()
    try:
        await invoke(lamp, "turn_on")
    except HomeAssistantError:
        pass
    else:
        raise AssertionError("Missing status was accepted")
    assert console.calls == [("status", "61")] and entry.runtime_data.status == "ready"
    console.fault = None
    uid = next(
        uid
        for uid, item in entry.runtime_data.devices.items()
        if item["kind"] == "light"
    )
    await configure(
        ["select"], {"signal": "channel 2 63"}, {"name": "Power", "role": "indicator"}
    )
    await configure(
        ["devices", "edit_device"],
        {"device": uid},
        {"name": "Ceiling", "room": "Kitchen"},
        {
            "on": "channel 2 61",
            "off": "channel 2 62",
            "state": "channel 2 63",
            "approve": True,
        },
    )
    uid = next(
        uid
        for uid, item in entry.runtime_data.devices.items()
        if item["kind"] == "light"
    )
    lamp = f"light.amx_dynet_amx_{uid}"
    assert entry.runtime_data._web_keys() == ["channel 2 63"]
    entry.runtime_data._record("channel 2 63", True)
    console.calls.clear()
    await invoke(lamp, "toggle")
    assert console.calls[:2] == [("status", "63"), ("status", "61")], console.calls
    assert [c for c in console.calls if c[0] != "status"] == [
        ("channelPush", "61"),
        ("channelRelease", "61"),
    ]
    print("PASS missing feedback blocked and stale toggle refreshed")
    console.fault = "device"
    console.calls.clear()
    try:
        await invoke(lamp, "turn_on")
    except HomeAssistantError:
        pass
    else:
        raise AssertionError("Mismatched panel accepted")
    assert console.calls == [("status", "61")], console.calls
    console.fault = None
    await configure(["tools", "lock"], {})
    assert all(not item["enabled"] for item in entry.runtime_data.devices.values())
    assert all(hass.states.get(e).state == "unavailable" for e in (lamp, ac))
    assert all(action == "status" for action, _ in console.calls), console.calls
    print("PASS mismatched target blocked before push, controls locked")


async def run(hass):
    console = Console()
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", console.request)
    async with TestServer(app, host="127.0.0.1") as server:

        def local(host, port, *, timeout):
            assert (host, port) == ("192.168.1.8", 8080)
            return HTTPConnection(server.host, server.port, timeout=timeout)

        with (
            patch("custom_components.amx_dynet.webconsole.HTTPConnection", local),
            patch("asyncio.open_connection", side_effect=AssertionError("ICSP")) as tcp,
        ):
            try:
                entry = await setup(hass, console)
                await exercise(hass, console, entry)
                await hass.config_entries.async_remove(entry.entry_id)
                await hass.async_block_till_done()
                await attach_plan(hass, console)
            finally:
                for entry in hass.config_entries.async_entries(DOMAIN):
                    if entry.state.name == "LOADED":
                        assert await hass.config_entries.async_unload(entry.entry_id)
            tcp.assert_not_called()


async def main():
    with tempfile.TemporaryDirectory() as folder:
        hass = HomeAssistant(folder)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        assert await bootstrap.async_from_config_dict(
            {
                "homeassistant": {"time_zone": "UTC"},
                "http": {"server_host": "127.0.0.1", "server_port": 18295},
            },
            hass,
        )
        await hass.async_start()
        try:
            async with asyncio.timeout(30):
                await run(hass)
            print("PASS WebConsole without ICSP on Home Assistant", __version__)
        finally:
            await hass.async_stop(force=True)


def loopback_only(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple):
        if args[1][0] not in ("127.0.0.1", "::1"):
            raise PermissionError("Only loopback connections allowed")


if __name__ == "__main__":
    sys.addaudithook(loopback_only)
    asyncio.run(main())
