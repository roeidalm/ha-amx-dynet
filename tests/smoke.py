"""End-to-end isolated HA setup with fragmenting TCP peers on loopback."""

import asyncio
from contextlib import asynccontextmanager
import json
import tempfile
from uuid import uuid4
import traceback
from pathlib import Path
from struct import pack
from unittest.mock import patch

import yaml
from dynalite_devices_lib.dynet import DynetPacket as Ref
from homeassistant import bootstrap, loader
from homeassistant.components import file_upload
from homeassistant.const import __version__
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.template import Template
from homeassistant.helpers.data_entry_flow import FlowManagerIndexView

DOMAIN = "amx_dynet"


def master(op, body, target=11007, system=7):
    header = (
        bytes([2])
        + pack(">H", 19 + len(body))
        + bytes.fromhex("02000001")
        + pack(">HHHHH", target, 1, system, 0, 1)
        + bytes.fromhex("0f0001")
        + pack(">H", op)
    )
    msg = header + body
    return msg + bytes([sum(msg) % 256])


async def receive(reader):
    prefix = await reader.readexactly(3)
    body = await reader.readexactly(int.from_bytes(prefix[1:], "big") + 1)
    msg = prefix + body
    assert sum(msg[:-1]) % 256 == msg[-1]
    return int.from_bytes(msg[20:22], "big"), msg[22:-1]


async def quiet(reader):
    try:
        async with asyncio.timeout(0.2):
            data = await reader.read(1)
            raise AssertionError(f"unexpected data or EOF {data!r}")
    except TimeoutError:
        pass


async def run(hass):
    from custom_components.amx_dynet import dynet
    from custom_components.amx_dynet.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    for i in range(1, 255):
        point = dynet.Point("light", 3, i)
        for level in [0, 1, 128, 254, 255]:
            assert (
                dynet.command(point, level)
                == Ref.set_channel_level_packet(3, i, level / 255, 0.5).msg
            )
        assert dynet.query(point) == Ref.request_channel_level_packet(3, i).msg
        assert (
            dynet.command(dynet.Point("preset", 4, i))
            == Ref.select_area_preset_packet(4, i, 0.5).msg
        )
    print("1778 DyNet frames OK")
    manager = hass.config_entries

    async def setup(mode, **data):
        menu = await manager.flow.async_init(DOMAIN, context={"source": "user"})
        result = await manager.flow.async_configure(
            menu["flow_id"], {"next_step_id": mode}
        )
        if data or mode == "amx":
            result = await manager.flow.async_configure(result["flow_id"], data)
        assert result["type"] == "create_entry", result
        await hass.async_block_till_done()
        entry = result["result"]
        assert entry.state.name == "LOADED", entry.state
        return entry

    async def open_option(entry, step):
        menu = await manager.options.async_init(entry.entry_id)
        if step not in menu["menu_options"]:
            parent = (
                "files"
                if step in ("upload", "export", "restore")
                else "devices"
                if step.endswith("_device") or step == "suggest"
                else "tools"
            )
            assert parent in menu["menu_options"], menu
            menu = await manager.options.async_configure(
                menu["flow_id"], {"next_step_id": parent}
            )
        assert step in menu["menu_options"], menu
        return await manager.options.async_configure(
            menu["flow_id"], {"next_step_id": step}
        )

    async def submit(form, row):
        assert form["type"] == "form", form
        schema = FlowManagerIndexView(manager.options)._prepare_result_json(form)[
            "data_schema"
        ]
        json.dumps(schema)
        return await manager.options.async_configure(form["flow_id"], row)

    async def options(entry, step, *inputs):
        form = await open_option(entry, step)
        for row in inputs:
            form = await submit(form, row)
        assert form["type"] == "create_entry", form
        await hass.async_block_till_done()

    def stage_upload(name, raw):
        # Stage bytes under HA's real upload lifecycle, without binding an HTTP port.
        uid = uuid4().hex
        base = Path(hass.config.config_dir) / "uploads"
        data = file_upload.FileUploadData(base, {uid: name})
        hass.data["file_upload"] = data
        (base / uid).mkdir(parents=True)
        (base / uid / name).write_bytes(raw)
        return uid, base / uid, data

    async def upload(entry, path, exclude):
        uid, folder, data = stage_upload(path.name, path.read_bytes())
        await options(entry, "upload", {"file": uid}, {"exclude": exclude})
        assert not folder.exists() and not data.files

    async def bind(entry, key, role=None):
        data = {"name": "בדיקה", "approve": True}
        if role:
            data["role"] = role
        await options(entry, "select", {"signal": key}, data)

    async def invoke(entity, service, **args):
        await hass.services.async_call(
            entity.split(".")[0], service, {"entity_id": entity, **args}, blocking=True
        )
        await hass.async_block_till_done()

    async def wait_state(entity, state):
        for _ in range(100):
            value = hass.states.get(entity)
            if value and value.state == state:
                return
            await asyncio.sleep(0.02)
        raise AssertionError((entity, state, value))

    demo = await setup("demo")
    for kind, index in (("switch", 1), ("fan", 2), ("media_player", 5)):
        eid = f"{kind}.amx_dynet_demo_de000000000{index}"
        await invoke(eid, "turn_on")
        await wait_state(eid, "on")
        if kind == "media_player":
            for command in ("media_play", "media_pause", "volume_up", "volume_down"):
                await invoke(eid, command)
        await invoke(eid, "turn_off")
        await wait_state(eid, "off")
    cover = "cover.amx_dynet_demo_de0000000003"
    await invoke(cover, "open_cover")
    await wait_state(cover, "open")
    await invoke(cover, "stop_cover")
    await invoke(cover, "close_cover")
    await wait_state(cover, "closed")
    climate = "climate.amx_dynet_demo_de0000000004"
    await invoke(climate, "set_hvac_mode", hvac_mode="heat")
    await wait_state(climate, "heat")
    await invoke(climate, "set_temperature", temperature=24)
    attrs = hass.states.get(climate).attributes
    assert attrs["temperature"] == 24 and attrs["current_temperature"] == 23.4, attrs
    await invoke(climate, "set_hvac_mode", hvac_mode="cool")
    await wait_state(climate, "cool")
    await invoke(climate, "turn_off")
    await wait_state(climate, "off")
    print("Five native HA platforms including climate and media services OK")
    await invoke("light.amx_dynet_demo_light_1_1", "turn_on", brightness=40)
    await invoke("button.amx_dynet_demo_preset_1_4", "press")
    await wait_state("light.amx_dynet_demo_light_1_1", "off")
    await wait_state("sensor.amx_dynet_demo_level_1_2", "23.4")
    examples = Path(__file__).resolve().parents[1] / "examples"
    dashboard = yaml.safe_load((examples / "demo.yaml").read_text())
    for section in dashboard["views"][0]["sections"]:
        for card in section["cards"]:
            if "entity" in card:
                assert hass.states.get(card["entity"]), card
            for row in card.get("entities", []):
                assert hass.states.get(row["entity"]), row
    template = Template((examples / "dashboard-template.jinja").read_text(), hass)
    manager.async_update_entry(demo, title="Renamed demo")
    assert "amx_dynet_demo" not in template.async_render(parse_result=False)
    print("Demo and dashboard OK")
    listen = await setup("listen", host="gateway")
    feedback = bytes(Ref.report_channel_level_packet(3, 2, 1, 1).msg)
    hass.bus.async_fire("dynalite_packet", {"host": "other", "packet": list(feedback)})
    await hass.async_block_till_done()
    assert not listen.runtime_data.seen
    hass.bus.async_fire(
        "dynalite_packet", {"host": "gateway", "packet": list(feedback)}
    )
    await wait_state("sensor.amx_dynet_listen_last", "light 3 2")
    print("HA bus filtering OK")
    queue = asyncio.Queue()
    server = await asyncio.start_server(
        lambda r, w: queue.put_nowait((r, w)), "127.0.0.1", 0
    )
    original = asyncio.open_connection

    failures = 0

    async def redirected(host, port):
        nonlocal failures
        if failures:
            failures -= 1
            raise ConnectionRefusedError("simulated master reboot")

        assert host in ("192.168.1.8", "192.168.1.9", "192.168.1.10")
        assert port in (1319, 12345)
        return await original("127.0.0.1", server.sockets[0].getsockname()[1])

    greeting = master(0x97, pack(">HH", 0, 7) + bytes(26) + b"Mock Master\0", 0)

    async def join():
        r, w = await queue.get()
        w.write(greeting[:5])
        await quiet(r)
        w.write(greeting[5:] + greeting)
        for expected in (0x97, 0x97, 0x90, 0x91, 0x92, 0x93, 0x94, 0x98):
            op, data = await receive(r)
            assert op == expected, (op, expected)
            assert data[:2] == pack(">H", 11007)
        w.write(master(0x501, pack(">HH", 11007, 7)))
        assert (await receive(r))[0] == 0x581
        await wait_state("sensor.amx_dynet_amx_status", "ready")
        return r, w

    @asynccontextmanager
    async def peer():
        try:
            yield
        finally:
            server.close()
            server.close_clients()
            await server.wait_closed()

    async with peer(), asyncio.timeout(75):
        with patch(
            "custom_components.amx_dynet.hub.asyncio.open_connection", redirected
        ):
            amx = await setup("amx")
            assert amx.runtime_data.status == "offline"
            assert hass.states.get("sensor.amx_dynet_amx_gaps").state == "unknown"
            stale_connect = await open_option(amx, "connect")
            source_id, folder, staged = stage_upload(
                "controls.axs",
                b"DEFINE_DEVICE\ndvPanel = 11001:3:0\n"
                b"DEFINE_CONSTANT\nLAMP_ON = 71\nDEFINE_EVENT\n"
                b"BUTTON_EVENT[dvPanel,LAMP_ON] {}\n"
                b"BUTTON_EVENT[dvPanel,keys[current]] {}\n",
            )
            source = await submit(await open_option(amx, "upload"), {"file": source_id})
            assert source["step_id"] == "source_panel"
            assert source["description_placeholders"] == {"count": "1", "skipped": "1"}
            assert not folder.exists() and not staged.files
            preview = await submit(source, {"source_panel": "11001"})
            assert preview["step_id"] == "preview"
            assert preview["description_placeholders"] == {
                "new": "1",
                "duplicates": "0",
                "skipped": "1",
                "pending": "1",
            }
            assert not amx.runtime_data.points
            assert (await submit(preview, {}))["type"] == "create_entry"
            await hass.async_block_till_done()
            assert amx.runtime_data.points == {
                "channel 3 71": {
                    "type": "indicator",
                    "name": "LAMP_ON",
                    "proposal": {"type": "button"},
                }
            }
            assert not hass.states.get("button.amx_dynet_amx_channel_3_71")
            assert amx.options["panel"] == amx.runtime_data.panel_id == 0
            assert (await submit(stale_connect, {"host": "192.168.1.8"}))[
                "reason"
            ] == "changed"
            assert "host" not in amx.data and queue.empty()
            stale_files = await open_option(amx, "files")
            await options(amx, "remove", {"signal": "channel 3 71"})
            stale_export = await manager.options.async_configure(
                stale_files["flow_id"], {"next_step_id": "export"}
            )
            assert (
                stale_export["reason"] == "changed"
                and amx.runtime_data.download is None
            )
            print("AXS source selection, read-only preview and stale forms OK")
            sample = Path(hass.config.config_dir) / "sample.xml"
            sample.write_text(
                '<page type="page"><name>Hall</name><button type="general"><na>Lamp</na><ch>7</ch></button></page>'
            )
            await upload(amx, sample, [])
            assert amx.runtime_data.points["channel 1 7"]["proposal"] == {
                "type": "button"
            }
            assert not hass.states.get("button.amx_dynet_amx_channel_1_7")
            await options(amx, "remove", {"signal": "channel 1 7"})
            await options(
                amx,
                "select",
                {"signal": "level 1 4"},
                {"name": "Level", "role": "number"},
                {"min": 20, "max": 40},
            )
            assert amx.runtime_data.points["level 1 4"]["type"] == "value"
            await options(amx, "remove", {"signal": "level 1 4"})
            await upload(
                amx,
                examples / "panel.csv",
                ["channel 1 61", "channel 1 62", "level 1 2", "level 2 4"],
            )
            assert list(amx.runtime_data.points) == ["level 1 3"]
            assert amx.runtime_data.points["level 1 3"]["type"] == "value"
            await options(
                amx,
                "select",
                {"signal": "level 1 3"},
                {"name": "Target", "role": "value"},
            )
            assert amx.runtime_data.points["level 1 3"]["proposal"] == {
                "type": "number",
                "min": 18,
                "max": 28,
            }
            assert not hass.states.get("number.amx_dynet_amx_level_1_3")
            assert queue.empty()
            await options(amx, "connect", {"host": "192.168.1.8"})
            r, w = await queue.get()
            w.write(greeting)
            assert await r.read() == b""
            w.close()
            await wait_state("sensor.amx_dynet_amx_status", "needs_panel")
            print("IP-only received greeting, no payload sent")
            await options(amx, "panel", {"panel": "11007"})
            r, w = await join()
            assert amx.runtime_data.points["level 1 3"]["proposal"]["min"] == 18
            menu = await manager.options.async_init(amx.entry_id)
            fid = menu["flow_id"]
            await manager.options.async_configure(fid, {"next_step_id": "enable"})
            refused = await manager.options.async_configure(
                fid, {"signals": ["level 1 3"], "approve": False}
            )
            assert refused["errors"].get("approve") == "approve"
            manager.options.async_abort(fid)
            await options(amx, "enable", {"signals": ["level 1 3"], "approve": True})
            await quiet(r)
            num = "number.amx_dynet_amx_level_1_3"
            assert hass.states.get(num).attributes["min"] == 18
            try:
                await amx.runtime_data.control("level 1 3", 17, role="number")
            except HomeAssistantError:
                pass
            else:
                raise AssertionError("out of range")
            await quiet(r)
            await invoke(num, "set_value", value=23)
            nt = pack(">4H", 11007, 1, 7, 3)
            assert await receive(r) == (0x8A, nt + bytes([32, 0, 23]))
            assert hass.states.get(num).state == "unknown"
            w.write(master(10, nt + bytes([32, 0, 22])))
            await wait_state(num, "22")
            await options(amx, "remove", {"signal": "level 1 3"})
            assert not hass.states.get(num)
            print(
                "Offline import, file cleanup, connection, control approval, number bounds and feedback OK"
            )
            address = pack(">4H", 11007, 1, 7, 61)
            level = pack(">4H", 11007, 1, 7, 2)
            walk = amx.runtime_data.walk
            assert walk.start()
            assert not walk.snapshot()["groups"]  # Exclude earlier level feedback.
            await quiet(r)
            w.write(master(6, address) + master(10, level + b"\x20\x00\xe9"))
            await wait_state("sensor.amx_dynet_amx_last", "level 1 2")
            await quiet(r)
            captured = walk.snapshot()
            assert captured["active"] and captured["reason"] == "recording"
            assert captured["events"] == 2
            assert captured["groups"] == [["channel 1 61", "level 1 2"]]
            try:
                await amx.runtime_data.control("channel 1 61")
            except HomeAssistantError:
                pass
            else:
                raise AssertionError("unmapped press")
            menu = await manager.options.async_init(amx.entry_id)
            fid = menu["flow_id"]
            await manager.options.async_configure(fid, {"next_step_id": "select"})
            await manager.options.async_configure(fid, {"signal": "channel 1 61"})
            refused = await manager.options.async_configure(
                fid, {"role": "button", "name": "Test", "approve": False}
            )
            assert "approve" in refused["errors"]
            assert "channel 1 61" not in amx.runtime_data.points
            manager.options.async_abort(fid)
            await wait_state("sensor.amx_dynet_amx_gaps", "3")
            await options(amx, "observe", {"exclude": ["level 1 3"]})
            await wait_state("sensor.amx_dynet_amx_gaps", "1")
            assert walk.snapshot() == {
                **captured,
                "active": False,
                "reason": "changed",
                "remaining": 0,
            }
            await quiet(r)
            print(
                "AMX walk heard two feedback signals, sent nothing and stopped on remap"
            )
            feedback_id = "binary_sensor.amx_dynet_amx_channel_1_61"
            await wait_state(feedback_id, "on")
            assert hass.states.get("sensor.amx_dynet_amx_level_1_2").state == "233"
            assert hass.states.get("button.amx_dynet_amx_channel_1_61") is None
            await bind(amx, "channel 1 61", "button")
            await wait_state(feedback_id, "on")
            await quiet(r)
            await invoke("button.amx_dynet_amx_channel_1_61", "press")
            assert await receive(r) == (0x84, address)
            assert await receive(r) == (0x85, address)
            await bind(amx, "level 1 2", "dimmer")
            await quiet(r)
            assert (
                hass.states.get("light.amx_dynet_amx_level_1_2").attributes[
                    "brightness"
                ]
                == 233
            )
            w.write(master(10, level + b"\x20\x00\x28"))
            await wait_state("light.amx_dynet_amx_level_1_2", "on")
            await invoke("light.amx_dynet_amx_level_1_2", "turn_on", brightness=115)
            assert await receive(r) == (0x8A, level + bytes([32, 0, 115]))
            dashboard = template.async_render(parse_result=False)
            live = json.loads(dashboard)
            print("live dashboard", dashboard[:130])
            assert (
                "light.amx_dynet_amx_level_1_2" in dashboard
                and "button.amx_dynet_amx_channel_1_61" in dashboard
            )
            assert "demo_light" not in dashboard and len(live["views"]) == 1
            d = await async_get_config_entry_diagnostics(hass, amx)
            assert (
                d["unmapped_signals"] == ["level 1 3"] and d["coverage"]["enabled"] == 2
            )
            assert d["received_message_counts"]["0x0097"] == 2
            assert "192.168." not in str(d) and "11007" not in str(d)
            failures = 1
            w.close()
            await wait_state("sensor.amx_dynet_amx_status", "disconnected")
            r, w = await join()
            assert failures == 0
            await quiet(r)
            assert await manager.async_reload(amx.entry_id)
            assert await r.read() == b""
            w.close()
            r, w = await join()
            await quiet(r)
            assert amx.runtime_data.panel_id == 11007
            assert set(amx.runtime_data.points) == {"channel 1 61", "level 1 2"}
            assert hass.states.get("light.amx_dynet_amx_level_1_2").state == "unknown"
            w.write(master(10, level + bytes([32, 0, 78])))
            await wait_state("light.amx_dynet_amx_level_1_2", "on")
            assert (
                hass.states.get("light.amx_dynet_amx_level_1_2").attributes[
                    "brightness"
                ]
                == 78
            )
            print("AMX retry after refused TCP, silent reconnect and mapping reload OK")
            await options(amx, "lock", {})
            await quiet(r)
            assert amx.runtime_data.points["channel 1 61"]["type"] == "indicator"
            assert amx.runtime_data.points["level 1 2"]["type"] == "value"
            assert hass.states.get("light.amx_dynet_amx_level_1_2") is None
            await options(
                amx,
                "enable",
                {"signals": ["level 1 2", "channel 1 61"], "approve": True},
            )
            await quiet(r)
            assert hass.states.get("button.amx_dynet_amx_channel_1_61")
            assert hass.states.get("light.amx_dynet_amx_level_1_2")
            await options(amx, "lock", {})
            await quiet(r)
            assert hass.states.get("button.amx_dynet_amx_channel_1_61") is None
            await options(
                amx,
                "duplicate",
                {"signal": "channel 1 61", "target": "channel 1 62", "name": "Off"},
            )
            await options(
                amx,
                "room",
                {"room": "מטבח", "signals": ["channel 1 61", "channel 1 62"]},
            )
            learn = await manager.options.async_init(amx.entry_id)
            fid = learn["flow_id"]
            await manager.options.async_configure(fid, {"next_step_id": "learn"})
            retry = await manager.options.async_configure(fid, {})
            assert retry["errors"].get("base") == "no_signal"
            state_addr = pack(">4H", 11007, 1, 7, 63)
            w.write(master(7, state_addr) + master(6, state_addr))
            await wait_state("sensor.amx_dynet_amx_last", "channel 1 63")
            form = await manager.options.async_configure(fid, {})
            assert (
                form["step_id"] == "detected"
                and form["description_placeholders"]["count"] == "1"
            ), form
            await manager.options.async_configure(fid, {"signal": "channel 1 63"})
            await manager.options.async_configure(
                fid, {"name": "Power", "role": "indicator", "approve": False}
            )
            await hass.async_block_till_done()
            await quiet(r)
            device_info = {"name": "Lamp", "room": "מטבח"}
            links = {
                "on": "channel 1 61",
                "off": "channel 1 62",
                "state": "channel 1 63",
            }
            await options(
                amx,
                "add_device",
                {"kind": "switch", **device_info},
                {**links, "approve": True},
            )
            uid = next(iter(amx.runtime_data.devices))
            switch = f"switch.amx_dynet_amx_{uid}"
            await wait_state(switch, "on")
            controls = template.async_render(parse_result=False)
            assert "מטבח" in controls and "switch.turn_on" in controls
            assert "switch.turn_off" in controls and switch in controls
            assert hass.states.get(switch).attributes["amx_room"] == "מטבח"
            assert amx.runtime_data.points["channel 1 62"]["room"] == "מטבח"
            await quiet(r)
            await invoke(switch, "turn_off")
            for op in (0x84, 0x85):
                assert await receive(r) == (op, pack(">4H", 11007, 1, 7, 62))
            assert hass.states.get(switch).state == "on"
            w.write(master(7, state_addr))
            await wait_state(switch, "off")
            await options(
                amx,
                "clone_device",
                {"device": uid},
                {"name": "Test copy", "room": "Room 2"},
                {**links, "approve": False},
            )
            copy = next(k for k in amx.runtime_data.devices if k != uid)
            assert not amx.runtime_data.devices[copy]["enabled"]
            assert copy not in template.async_render(parse_result=False)
            await options(amx, "delete_device", {"device": copy})
            assert len(amx.runtime_data.devices) == 1
            from custom_components.amx_dynet.backup import dump_backup

            raw = dump_backup("amx", amx.runtime_data.points, amx.runtime_data.devices)
            assert "מטבח" in raw.decode() and "192.168." not in raw.decode()
            base = Path(hass.config.config_dir) / "restore"
            file_id = uuid4().hex
            data = file_upload.FileUploadData(base, {file_id: "home.json"})
            hass.data["file_upload"] = data
            (base / file_id).mkdir(parents=True)
            (base / file_id / "home.json").write_bytes(raw)
            await options(amx, "restore", {"file": file_id}, {"confirm": True})
            assert not (base / file_id).exists()
            await wait_state(switch, "unavailable")
            assert not amx.runtime_data.devices[uid]["enabled"]
            assert not hass.states.get("button.amx_dynet_amx_channel_1_61")
            await quiet(r)
            await options(
                amx,
                "edit_device",
                {"device": uid},
                device_info,
                {**links, "approve": True},
            )
            await wait_state(switch, "off")
            await options(amx, "lock", {})
            await wait_state(switch, "unavailable")
            try:
                await amx.runtime_data.device_control(uid, "on")
            except HomeAssistantError:
                pass
            else:
                raise AssertionError("locked switch")
            await quiet(r)
            print(
                "Feedback learning, room grouping, compose, live control, duplicate, read-only restore, re-enable and lock OK"
            )
            # Test the bundled whole-room example against a separate offline plan.
            plan = await setup("amx")
            await upload(plan, examples / "rooms.csv", [])
            await options(plan, "suggest", {"devices": [str(i) for i in range(5)]})
            assert len(plan.runtime_data.devices) == 5
            for device in plan.runtime_data.devices.values():
                assert device["room"] == "סלון" and not device["enabled"]
            assert await manager.async_unload(plan.entry_id)
            print("Five Hebrew name-based device suggestions staged offline OK")
            w.write(master(2, b""))
            assert await r.read() == b""
            w.close()
            await wait_state("sensor.amx_dynet_amx_status", "rejected")
            print(
                "ICSP registration, filtered mapping, press/release, level, reconnect, lock, rejection OK"
            )
            bad = await setup("amx", host="192.168.1.10", panel="12000")
            r, w = await queue.get()
            w.write(b"not ICSP")
            assert await r.read() == b""
            w.close()
            assert bad.runtime_data.status == "unsupported"
            dy = await setup("dynet", host="192.168.1.9")
            r, w = await queue.get()
            w.write(feedback)
            await wait_state("sensor.amx_dynet_dynet_last", "light 3 2")
            await quiet(r)
            await options(dy, "observe", {})
            await wait_state("sensor.amx_dynet_dynet_light_3_2", "255")
            await bind(dy, "light 3 2", "dimmer")
            await bind(dy, "light 3 4", "value")
            await quiet(r)
            # Reconnect to a silent bus with both approved and read-only mappings.
            assert await manager.async_reload(dy.entry_id)
            assert await r.read() == b""
            w.close()
            r, w = await queue.get()
            await wait_state("sensor.amx_dynet_dynet_status", "listening")
            expected_query = Ref.request_channel_level_packet(3, 2).msg
            read_levels = await open_option(dy, "read_levels")
            await quiet(r)
            first_read = asyncio.create_task(submit(read_levels, {}))
            assert await r.readexactly(8) == expected_query
            result = await first_read
            assert result["reason"] == "read_complete"
            assert result["description_placeholders"]["count"] == "0"
            assert dy.runtime_data.status == "listening" and not dy.runtime_data.values
            await quiet(r)
            second_read = asyncio.create_task(
                submit(await open_option(dy, "read_levels"), {})
            )
            assert await r.readexactly(8) == expected_query
            w.write(Ref.report_channel_level_packet(3, 4, 1, 1).msg)
            await wait_state("light.amx_dynet_dynet_light_3_2", "unknown")
            assert not second_read.done()
            try:
                await invoke("light.amx_dynet_dynet_light_3_2", "toggle")
            except HomeAssistantError:
                pass
            else:
                raise AssertionError("unknown dimmer toggled without feedback")
            await quiet(r)
            w.write(b"noise" + feedback)
            result = await second_read
            assert result["reason"] == "read_complete"
            assert result["description_placeholders"]["count"] == "1"
            await wait_state("light.amx_dynet_dynet_light_3_2", "on")
            print(
                "Manual DyNet reads on silent bus, matching feedback and unknown toggle guard OK"
            )
            await invoke("light.amx_dynet_dynet_light_3_2", "turn_off")
            assert (
                await r.readexactly(8) == Ref.set_channel_level_packet(3, 2, 0, 0.5).msg
            )
            assert await r.readexactly(8) == Ref.request_channel_level_packet(3, 2).msg
            w.write(Ref.report_channel_level_packet(3, 2, 0, 0).msg)
            await wait_state("light.amx_dynet_dynet_light_3_2", "off")
            while "light 3 2" not in dy.runtime_data.confirmed:
                await asyncio.sleep(0.01)
            assert not hass.states.get(
                "light.amx_dynet_dynet_light_3_2"
            ).attributes.get("assumed_state")
            assert queue.empty()
            for entry in (amx, bad, dy, listen, demo):
                assert await manager.async_unload(entry.entry_id)
            assert await r.read() == b""
            w.close()
            print(
                "Unsupported endpoint stop, DyNet active/observe, feedback and unload OK"
            )


async def main():
    with tempfile.TemporaryDirectory() as folder:
        hass = HomeAssistant(folder)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        assert await bootstrap.async_from_config_dict(
            {
                "homeassistant": {"time_zone": "UTC"},
                "http": {"server_host": "127.0.0.1", "server_port": 18293},
            },
            hass,
        )
        await hass.async_start()
        try:
            await run(hass)
            print("PASS", __version__)
        except Exception:
            traceback.print_exc()
            for entry in hass.config_entries.async_entries(DOMAIN):
                if entry.state.name == "LOADED":
                    await hass.config_entries.async_unload(entry.entry_id)
            raise
        finally:
            await hass.async_stop(force=True)


if __name__ == "__main__":
    asyncio.run(main())
