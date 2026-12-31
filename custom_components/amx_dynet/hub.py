"""One connection per entry. Share observation, diagnostics and routing."""

import asyncio
from collections import OrderedDict
from contextlib import suppress
import socket
from time import monotonic

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import demo, dynet, icsp
from .const import AMX, DEMO, DOMAIN, DYNET, LISTEN
from .devices import FEEDBACK, authorized
from .learning import Learner, Walk

DYNET_REFRESH_LIMIT = 16
DYNET_REPORT_TIMEOUT = 2


def _keepalive(writer):
    """Detect a broken TCP connection without sending DyNet application data."""
    if (sock := writer.get_extra_info("socket")) is None:
        return
    with suppress(OSError):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    for name, value in (
        ("TCP_KEEPIDLE", 60),
        ("TCP_KEEPINTVL", 15),
        ("TCP_KEEPCNT", 4),
    ):
        if (option := getattr(socket, name, None)) is not None:
            with suppress(OSError):
                sock.setsockopt(socket.IPPROTO_TCP, option, value)


class Hub:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.connection_data = dict(entry.data)
        self.mode = entry.data["mode"]
        self.offline = self.mode == AMX and "host" not in entry.data
        self.panel_id = entry.options.get("panel", 0)
        self.points = (
            demo.POINTS if self.mode == DEMO else dict(entry.options.get("points", {}))
        )
        self.device_builders = {}
        self.update_devices(
            demo.DEVICES if self.mode == DEMO else entry.options.get("devices", {})
        )
        self.learner = Learner()
        self.walk = Walk()
        self.unsupported = {}
        self.download = None
        self.seen = hass.data.setdefault(DOMAIN, {}).setdefault(
            entry.entry_id, OrderedDict()
        )
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.status = "connecting"
        self.received = {}
        self.capabilities_sent = False
        self.values = {}
        self.builders = {}
        self.generation = 0
        self._suspended = False
        self._stopped = False
        self._refresh_pending = None
        self._refresh_start = 0
        self.confirmed = set()
        self.last = None
        self.writer = self.task = self.panel = None
        self.send_lock = asyncio.Lock()
        self.next_write = 0
        self.readbacks = {}
        if self.mode == DEMO:
            self.status = "ready"
            self.values = dict(demo.VALUES)
            self.confirmed.update(self.values)

    def update_devices(self, devices):
        self.devices = dict(devices)
        self.linked = {
            k
            for item in self.devices.values()
            if item["enabled"]
            for k in item["links"].values()
        }

    def device_ready(self, uid):
        item = self.devices.get(uid)
        return bool(
            self.status == "ready"
            and not self._suspended
            and item
            and item["enabled"]
            and authorized(item, self.points)
        )

    async def device_control(self, uid, slot, value=None):
        if (
            not self.device_ready(uid)
            or slot in FEEDBACK
            or (slot == "target") != (value is not None)
        ):
            raise HomeAssistantError("Device is unavailable or action is not verified")
        key = self.devices[uid]["links"].get(slot)
        if not key:
            raise HomeAssistantError("Action is not mapped")
        await self.control(key, value, role="number" if slot == "target" else None)

    @callback
    def notify(self):
        async_dispatcher_send(self.hass, self.signal)

    @callback
    def start(self):
        if self.offline:
            self.status = "offline"
        elif self.mode == LISTEN:
            self.status = "listening"
            self.entry.async_on_unload(
                self.hass.bus.async_listen("dynalite_packet", self._event)
            )
        elif self.mode != DEMO:
            self.task = self.entry.async_create_background_task(
                self.hass, self._run(), "AMX & DyNet Local"
            )
            self.entry.async_on_unload(
                self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self.stop)
            )
        self.notify()

    @callback
    def _event(self, event):
        if event.data.get("host") != self.entry.data["host"]:
            return
        raw = event.data.get("packet")
        if (
            isinstance(raw, (list, tuple, bytes, bytearray))
            and len(raw) == 8
            and all(type(x) is int and 0 <= x <= 255 for x in raw)
        ):
            if observation := dynet.decode(bytes(raw)):
                self._dy_event(observation)

    def _dy_event(self, event):
        if event.report and self._refresh_pending:
            reply = self._refresh_pending.get(event.point)
            if reply is not None and not reply.done():
                reply.set_result(None)
        if event.point.kind == "preset" and not event.report:
            self._invalidate(event.point.area)
        self._record(event.point.key, event.level, event.report)

    def _invalidate(self, area):
        for key in list(self.values):
            if key.startswith(f"light {area} "):
                self.values.pop(key, None)
                self.confirmed.discard(key)

    def _record(self, key, value, report=True):
        self.last = key
        changed = key not in self.values or value != self.values[key]
        self.learner.record(key, changed)
        self.walk.record(key, changed)
        self.seen[key] = self.seen.get(key, 0) + 1
        self.seen.move_to_end(key)
        if len(self.seen) > 512:
            expired, _ = self.seen.popitem(last=False)
            if expired not in self.points:
                self.values.pop(expired, None)
                self.confirmed.discard(expired)
        self.values[key] = value
        if report:
            self.confirmed.add(key)
        else:
            self.confirmed.discard(key)
        previous = self.status
        self.status = "ready"
        if previous != "ready" or key.startswith("preset "):
            self.notify()
        else:
            # Limit steady-state work to matching entities and inventory sensors.
            async_dispatcher_send(self.hass, f"{self.signal}_monitor")
            async_dispatcher_send(self.hass, f"{self.signal}_{key}")

    def invalidate_pending(self, *, reason="changed"):
        """End the current walk and invalidate queued sends and outstanding reads."""
        self.walk.stop(reason)
        self.generation += 1
        for task in list(self.readbacks.values()):
            task.cancel()
        if self._refresh_pending:
            for reply in self._refresh_pending.values():
                reply.cancel()

    def suspend(self):
        """Close the action gate before the first await of an unload or reload."""
        if not self._suspended:
            self._suspended = True
            self.download = None
            self.invalidate_pending()

    def _current_mapping(self):
        options = self.entry.options
        return self.mode == DEMO or (
            self.connection_data == self.entry.data
            and self.panel_id == options.get("panel", 0)
            and self.points == options.get("points", {})
            and self.devices == options.get("devices", {})
        )

    def resume(self):
        """A failed unload can resume only the still-current configuration."""
        if self._suspended and not self._stopped and self._current_mapping():
            self._suspended = False
            self.notify()

    async def stop(self, event=None):
        self._stopped = True
        self.suspend()
        if self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None

    def _count(self, frame):
        key = f"0x{frame.opcode:04x}"
        if frame.opcode not in icsp.HANDLED and (
            key in self.unsupported or len(self.unsupported) < 32
        ):
            self.unsupported[key] = self.unsupported.get(key, 0) + 1
        if key in self.received or len(self.received) < 32:
            self.received[key] = self.received.get(key, 0) + 1

    async def _amx(self, reader, writer):
        async with asyncio.timeout(8):
            first = await icsp.receive(reader)
        self._count(first)
        icsp.greeting(first)
        if not self.panel_id:
            # Address-only mode reads one greeting and sends zero application bytes.
            self.status = "needs_panel"
            return
        panel = self.panel = icsp.Panel(
            self.panel_id, writer.get_extra_info("sockname")[0]
        )
        self.status = "registering"
        self.notify()
        frame = first
        deadline = monotonic() + 20
        while True:
            replies, observed = panel.handle(frame)
            if replies:
                writer.write(b"".join(replies))
                async with asyncio.timeout(4):
                    await writer.drain()
            self.capabilities_sent = panel.advertised
            if observed:
                self._record(*observed)
            elif panel.ready and self.status != "ready":
                self.status = "ready"
                self.notify()
            elif panel.advertised and not panel.ready and self.status != "waiting":
                self.status = "waiting"
                self.notify()
            async with asyncio.timeout(
                120 if panel.ready else max(0, deadline - monotonic())
            ):
                frame = await icsp.receive(reader)
                self._count(frame)

    async def _run(self):
        delay = 3
        while True:
            established = False
            try:
                async with asyncio.timeout(7):
                    reader, writer = await asyncio.open_connection(
                        self.connection_data["host"], self.connection_data["port"]
                    )
                self.capabilities_sent = False
                self.writer = writer
                self.status = "listening"
                self.notify()
                if self.mode == AMX:
                    await self._amx(reader, writer)
                    return
                _keepalive(writer)
                stream = dynet.Stream()
                while chunk := await reader.read(1024):
                    for event in stream.feed(chunk):
                        self._dy_event(event)
                raise ConnectionError
            except icsp.Unsupported as error:
                self.status = str(error)
                return
            except (OSError, asyncio.IncompleteReadError):
                established = self.status == "ready"
                # A configured panel may start before the controller. Back off on
                # transport outages, but do not repeat IP-only or failed handshakes.
                retry_transport = self.panel_id and self.writer is None
                if self.mode == AMX and not established and not retry_transport:
                    self.status = (
                        "no_greeting" if self.writer is not None else "disconnected"
                    )
                    if self.panel:
                        self.status = "unconfirmed"
                    return
                self.status = "disconnected"
            finally:
                self.invalidate_pending(reason="disconnected")
                if self.writer:
                    self.writer.close()
                self.writer = self.panel = None
                self.values.clear()
                self.confirmed.clear()
                self.notify()
            if established:
                delay = 3
            await asyncio.sleep(delay)
            delay = min(60, delay * 2)

    async def refresh_dynet(self):
        """Manually request one batch of approved dimmers, counting fresh reports."""
        writer = self.writer
        if (
            self.mode != DYNET
            or self._suspended
            or not self._current_mapping()
            or self.status not in ("ready", "listening")
            or writer is None
            or writer.is_closing()
            or self._refresh_pending is not None
        ):
            raise HomeAssistantError("DyNet refresh is unavailable or already running")
        keys = [
            key
            for key, item in self.points.items()
            if key.startswith("light ") and item["type"] == "dimmer"
        ]
        if not keys:
            raise HomeAssistantError("No approved DyNet dimmers")
        start = self._refresh_start % len(keys)
        batch = keys[start : start + DYNET_REFRESH_LIMIT]
        epoch = self.generation
        pending = self._refresh_pending = {}
        try:
            async with asyncio.timeout(8):
                for key in batch:
                    if epoch != self.generation:
                        raise HomeAssistantError("DyNet connection or mapping changed")
                    _, area, number = key.split()
                    point = dynet.Point("light", int(area), int(number))
                    await self._send(writer, query=point)
            done, _ = await asyncio.wait(pending.values(), timeout=DYNET_REPORT_TIMEOUT)
            if (
                epoch != self.generation
                or writer is not self.writer
                or writer.is_closing()
                or not self._current_mapping()
            ):
                raise HomeAssistantError("DyNet connection or mapping changed")
            self._refresh_start = (start + len(batch)) % len(keys)
            return len(done)
        except TimeoutError as exc:
            raise HomeAssistantError("Timed out sending DyNet queries") from exc
        finally:
            for reply in pending.values():
                reply.cancel()
            self._refresh_pending = None

    async def _send(self, writer, build=None, *, query=None):
        epoch = self.generation
        async with self.send_lock:
            if self.next_write > monotonic():
                await asyncio.sleep(self.next_write - monotonic())
            if (
                epoch != self.generation
                or self._suspended
                or not self._current_mapping()
                or (
                    self.status != "ready"
                    and not (
                        query is not None
                        and self.mode == DYNET
                        and self.status == "listening"
                    )
                )
                or writer is None
                or self.writer is not writer
                or writer.is_closing()
            ):
                raise HomeAssistantError("Connection not ready")
            try:
                if query is not None:
                    # Register under the send lock so earlier traffic cannot count.
                    self._refresh_pending[query] = self.hass.loop.create_future()
                    writer.write(dynet.query(query))
                else:
                    writer.write(build())
                self.next_write = monotonic() + 0.22
                async with asyncio.timeout(4):
                    await writer.drain()
            except OSError as exc:
                writer.close()
                raise HomeAssistantError("Send failed") from exc

    def _refresh(self, writer, point):
        if prior := self.readbacks.pop(point, None):
            prior.cancel()

        async def read():
            try:
                await asyncio.sleep(0.8)
                with suppress(HomeAssistantError):
                    await self._send(writer, lambda: dynet.query(point))
            finally:
                if self.readbacks.get(point) is asyncio.current_task():
                    self.readbacks.pop(point, None)

        self.readbacks[point] = self.entry.async_create_background_task(
            self.hass, read(), "DyNet feedback"
        )

    async def control(self, key, level=None, *, role=None):
        item = self.points.get(key)
        expected = (
            "button" if level is None else "number" if role == "number" else "dimmer"
        )
        if (
            self.mode == LISTEN
            or self._suspended
            or not self._current_mapping()
            or not item
            or item["type"] != expected
            or self.status != "ready"
        ):
            raise HomeAssistantError(
                "This action is not mapped or the gateway is offline"
            )
        if expected == "number" and (
            type(level) is not int or not item["min"] <= level <= item["max"]
        ):
            raise HomeAssistantError("Outside the configured working range")
        if level is not None and (type(level) is not int or not 0 <= level <= 255):
            raise HomeAssistantError("Invalid level")
        if self.mode == DEMO:
            demo.simulate(self, key, level)
            return
        writer = self.writer
        if self.mode == AMX:
            if self.panel is None:
                raise HomeAssistantError("No panel")
            await self._send(writer, lambda: self.panel.action(key, level))
            # Do not infer the state of an AMX endpoint from an outbound press.
            return
        kind, p, n = key.split()
        point = dynet.Point(kind, int(p), int(n))
        epoch = self.generation
        await self._send(writer, lambda: dynet.command(point, level))
        if self.writer is not writer or epoch != self.generation:
            return
        if level is None:
            self._invalidate(point.area)
        else:
            self.values[key] = level
            self.confirmed.discard(key)
            self._refresh(writer, point)
        self.notify()
