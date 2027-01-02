"""Bounded WebConsole input capture. No registration or changes to the NI."""

import asyncio
from collections import deque
from math import ceil
from time import monotonic

from . import diagnostic_feed
from .inventory import Inventory
from .profile import MAX_POINTS
from .studio import MAX_EVENTS
from .webconsole import WebError

INTERVAL = 5.0
DURATION = 20 * 60


class LiveDiagnostics:
    """One explicit capture per entry. The first read discards queued history."""

    def __init__(self, hub):
        self.hub = hub
        settings = hub.connection_data
        self.origin = f"{settings['device']}:{settings['system']}"
        self.filter = diagnostic_feed.Capture(settings["device"], settings["system"])
        self.inventory = Inventory()
        self.last = deque(maxlen=3)
        self.phase = "starting"
        self.polls = 0
        self.reason = ""
        self.deadline = monotonic() + DURATION
        self.requested = asyncio.Event()
        self.task = None

    @property
    def active(self):
        return self.phase != "done"

    def start(self):
        hub = self.hub
        if not hub.webconsole or hub.capturing or hub._suspended or hub._stopped:
            raise ValueError
        # Invalidate any older operation still waiting on a preflight read.
        hub.invalidate_pending()
        hub.capture = self
        self.task = hub.entry.async_create_background_task(
            hub.hass, self._run(), "AMX WebConsole Diagnostics"
        )

    def stop(self):
        if not self.active or self.requested.is_set():
            raise ValueError
        self.phase = "stopping"
        self.requested.set()

    def abort(self):
        """Invalidate the session immediately when a binding changes."""
        if self.active:
            self._finish("changed")
            if self.task:
                self.task.cancel()

    def _finish(self, reason):
        if self.active:
            self.phase = "done"
            self.reason = reason
            if self.hub.capture is self:
                self.hub.capture = None

    def snapshot(self):
        return {
            "active": self.active,
            "events": self.inventory.count,
            "remaining": max(0, ceil(self.deadline - monotonic()))
            if self.active
            else 0,
            "reason": self.reason or "recording",
            "diagnostics": {
                "phase": self.phase,
                "reason": self.reason,
                "polls": self.polls,
                "last": list(self.last),
            },
        }

    def _consume(self, rows):
        baseline = not self.polls
        self.polls += 1
        for key in self.filter.feed(rows, baseline=baseline):
            self.inventory.add([key])
            self.last.append(key)
            if (
                len(self.inventory.rows) >= MAX_POINTS
                or self.inventory.count >= MAX_EVENTS
            ):
                self._finish("limit")
                break

    def _valid(self):
        hub = self.hub
        return (
            self.active
            and hub.capture is self
            and not hub._suspended
            and not hub._stopped
            and hub._current_mapping()
        )

    async def _run(self):
        hub = self.hub
        try:
            while self._valid():
                async with hub.send_lock:
                    if not self._valid():
                        return
                    # Stop drains once, including any taps since the last refresh.
                    final = self.requested.is_set()
                    rows = await hub.hass.async_add_executor_job(
                        diagnostic_feed.fetch, hub.connection_data
                    )
                    if not self._valid():
                        return
                    self._consume(rows)
                if not self.active:
                    return
                if final:
                    self._finish("stopped")
                    return
                if monotonic() >= self.deadline:
                    self._finish("timeout")
                    return
                if not self.requested.is_set():
                    self.phase = "recording"
                    try:
                        async with asyncio.timeout(
                            min(INTERVAL, max(0, self.deadline - monotonic()))
                        ):
                            await self.requested.wait()
                    except TimeoutError:
                        pass
        except WebError as error:
            reason = str(error)
            if reason == "web_basic":
                reason = "web_auth"
            if reason not in {
                "web_auth",
                "web_tls",
                "cannot_connect",
                "invalid_response",
            }:
                reason = "invalid_response"
            self._finish(reason)
        finally:
            self._finish("changed")
