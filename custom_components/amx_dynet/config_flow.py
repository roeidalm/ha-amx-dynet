"""Simple connection first. Bind named entities only after identifying a signal."""

from ipaddress import IPv4Address, IPv4Network

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import selector

from . import batch, diagnostic_feed, review, webconsole
from .studio import parse_notifications
from .hub import DYNET_REFRESH_LIMIT
from .backup import MAX_DEVICES
from .devices import authorized, validate_device
from .management import Management, activated, valid_label
from .const import AMX, DEMO, DOMAIN, DYNET, LISTEN, TYPES, WRITES, normalize, readonly

NETWORKS = [IPv4Network(i) for i in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def endpoint(value, mode):
    host, colon, port = value.strip().partition(":")
    address = IPv4Address(host)
    if not any(address in network for network in NETWORKS):
        raise ValueError
    port = (
        int(port)
        if colon
        else {AMX: 1319, DYNET: 12345, "https": 443, "http": 80}[mode]
    )
    if not 1 <= port <= 65535:
        raise ValueError
    return host, port


def choose(items, custom=False, translation=None):
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=items,
            custom_value=custom,
            mode=selector.SelectSelectorMode.DROPDOWN,
            **({"translation_key": translation} if translation else {}),
        )
    )


def many(items):
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            multiple=True,
            mode=selector.SelectSelectorMode.DROPDOWN,
            options=[
                {"value": k, "label": batch.label(k, v)} for k, v in items.items()
            ],
        )
    )


def panel_number(data):
    raw = str(data.get("panel", "")).strip()
    if not raw:
        return 0
    number = int(raw)
    if not 10000 <= number <= 19999:
        raise ValueError
    return number


class WebSetup:
    """Use one new press from Diagnostics or a manually supplied input address."""

    async def async_step_webconsole(self, user_input=None):
        errors = {}
        if user_input is not None:
            secure = user_input.get("https", False)
            try:
                host, port = endpoint(user_input["host"], "https" if secure else "http")
            except ValueError:
                errors["host"] = "invalid_host"
            target = {}
            row = user_input.get("address", "").strip()
            if row:
                try:
                    if len(row) > 512 or "\n" in row or "\r" in row:
                        raise ValueError
                    events, skipped = parse_notifications(row)
                    device, system, key = events[0]
                    if skipped or not key.startswith("channel "):
                        raise ValueError
                    target = dict(device=device, system=system, probe=key)
                except ValueError:
                    errors["address"] = "invalid_push"
            if not errors:
                self._paired = False
                self._web_settings = dict(
                    mode=AMX,
                    transport="webconsole",
                    host=host,
                    port=port,
                    https=secure,
                    **target,
                )
                uid = f"webconsole-{host}:{port}"
                if any(
                    e.unique_id == uid
                    for e in self.hass.config_entries.async_entries(DOMAIN)
                ):
                    return self.async_abort(reason="already_configured")
                return await self._verify_web()
        return self._web_form(errors)

    def _web_form(self, errors):
        return self.async_show_form(
            step_id="webconsole",
            data_schema=vol.Schema(
                {
                    vol.Required("host"): str,
                    vol.Optional("address"): str,
                    vol.Optional("https", default=False): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_web_login(self, user_input=None):
        errors = {}
        if user_input is not None:
            username = user_input["username"].strip()
            password = user_input["password"]
            if (
                username
                and ":" not in username
                and password
                and max(len(username), len(password)) <= 256
            ):
                return await self._verify_web(username=username, password=password)
            errors["base"] = "web_auth"
        return self._login_form(errors)

    def _login_form(self, errors):
        return self.async_show_form(
            step_id="web_login",
            data_schema=vol.Schema(
                {
                    vol.Required("username"): str,
                    vol.Required("password"): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    ),
                }
            ),
            errors=errors,
        )

    def _web_failure(self, error, settings):
        reason = str(error)
        if reason == "web_basic":
            return self._login_form({})
        if reason == "web_auth" and "username" in settings:
            return self._login_form({"base": reason})
        return self._web_form({"base": reason})

    async def async_step_web_pair(self, user_input=None):
        """Collect a single new source after the user presses a known lamp."""
        errors = {}
        if user_input is not None:
            settings = self._web_settings
            try:
                rows = await self.hass.async_add_executor_job(
                    diagnostic_feed.fetch, settings
                )
            except webconsole.WebError as exc:
                return self._web_failure(exc, settings)
            # A repeated snapshot alone cannot identify the owner's new press.
            candidates = {
                row[2:] for row in rows if not row[1] and row not in self._web_prior
            }
            self._web_prior = set(rows)
            if len(candidates) == 1:
                device, system, key = candidates.pop()
                self._web_settings = {
                    **settings,
                    "device": device,
                    "system": system,
                    "probe": key,
                }
                self._paired = True
                self._web_prior.clear()
                return await self.async_step_web_confirm()
            errors["base"] = "web_multiple" if candidates else "web_no_press"
        return self.async_show_form(
            step_id="web_pair", data_schema=vol.Schema({}), errors=errors
        )

    async def async_step_web_confirm(self, user_input=None):
        if user_input is not None:
            return await self._verify_web()
        settings = self._web_settings
        _, port, channel = settings["probe"].split()
        address = f"{settings['device']}:{port}:{settings['system']}"
        return self.async_show_form(
            step_id="web_confirm",
            data_schema=vol.Schema({}),
            description_placeholders={"address": address, "channel": channel},
        )

    async def _verify_web(self, **credentials):
        settings = {**self._web_settings, **credentials}
        try:
            if "probe" not in settings:
                rows = await self.hass.async_add_executor_job(
                    diagnostic_feed.fetch, settings
                )
                self._web_prior = set(rows)
                self._web_settings = settings
                return await self.async_step_web_pair()
            await self.hass.async_add_executor_job(
                webconsole.status, settings, settings["probe"]
            )
        except webconsole.WebError as exc:
            # Successful input detection is enough for a read-only learning entry.
            # Keep it independent of permission to use the Emulate page.
            if getattr(self, "_paired", False) and "probe" in settings:
                self._control_error = (
                    "web_auth" if str(exc) == "web_basic" else str(exc)
                )
                return await self.async_step_web_readonly()
            return self._web_failure(exc, settings)
        return await self._create_web(settings)

    async def async_step_web_readonly(self, user_input=None):
        if user_input is not None:
            return await self._create_web(
                {**self._web_settings, "diagnostics_only": True}
            )
        return self.async_show_form(
            step_id="web_readonly",
            data_schema=vol.Schema({}),
            errors={"base": self._control_error},
        )

    async def _create_web(self, settings):
        uid = f"webconsole-{settings['host']}:{settings['port']}"
        title = f"AMX WebConsole · {settings['host']}"
        if isinstance(self, config_entries.ConfigFlow):
            await self.async_set_unique_id(uid)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=title, data=settings, options={"panel": 0}
            )
        if self.stale or "host" in self.config_entry.data or self.mode != AMX:
            return self.async_abort(reason="changed")
        manager = self.hass.config_entries
        if any(e.unique_id == uid for e in manager.async_entries(DOMAIN)):
            return self.async_abort(reason="already_configured")
        manager.async_update_entry(
            self.config_entry, data=settings, unique_id=uid, title=title
        )
        return self.async_create_entry(data=dict(self.config_entry.options))


class Flow(WebSetup, config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(
            step_id="user", menu_options=[AMX, "webconsole", DYNET, LISTEN, DEMO]
        )

    async def async_step_demo(self, user_input=None):
        await self.async_set_unique_id(DEMO)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="AMX & DyNet · Demo", data={"mode": DEMO})

    async def async_step_amx(self, user_input=None):
        return await self._source(AMX, user_input)

    async def async_step_dynet(self, user_input=None):
        return await self._source(DYNET, user_input)

    async def async_step_listen(self, user_input=None):
        return await self._source(LISTEN, user_input)

    async def _source(self, mode, data):
        errors = {}
        fields = {vol.Required("host"): str}
        if mode == AMX:
            fields = {vol.Optional("host"): str, vol.Optional("panel"): str}
        if data is not None:
            host = data.get("host", "").strip()
            if mode == AMX and not host and not data.get("panel", "").strip():
                await self.async_set_unique_id("amx_plan")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="AMX NetLinx · Offline",
                    data={"mode": AMX},
                    options={"panel": 0},
                )
            options = {}
            settings = {"mode": mode}
            if mode == LISTEN:
                if not host or len(host) > 253:
                    errors["host"] = "invalid_host"
            else:
                try:
                    host, settings["port"] = endpoint(host, mode)
                except ValueError:
                    errors["host"] = "invalid_host"
            if mode == AMX:
                try:
                    options["panel"] = panel_number(data)
                except ValueError:
                    errors["panel"] = "invalid_panel"
            if not errors:
                settings["host"] = host
                key = f"{host.lower()}:{settings.get('port', 'events')}"
                await self.async_set_unique_id(key)
                self._abort_if_unique_id_configured()
                title = {AMX: "AMX NetLinx", DYNET: "DyNet", LISTEN: "Dynalite events"}[
                    mode
                ]
                return self.async_create_entry(
                    title=f"{title} · {host}", data=settings, options=options
                )
        return self.async_show_form(
            step_id=mode, data_schema=vol.Schema(fields), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return Options()


class Options(WebSetup, Management, config_entries.OptionsFlow):
    multiple = staticmethod(many)
    selected = None

    @property
    def points(self):
        return dict(self.config_entry.options.get("points", {}))

    @property
    def mode(self):
        return self.config_entry.data["mode"]

    @property
    def stale(self):
        return self.initial != (self.config_entry.data, self.config_entry.options)

    def save(self, *, reset_review=False, **changes):
        if self.stale:
            return self.async_abort(reason="changed")
        if len(changes.get("points", {})) > batch.MAX_POINTS:
            return self.async_abort(reason="limit")
        points = changes.get("points", self.points)
        devices = dict(changes.get("devices", self.devices))
        if len(devices) > MAX_DEVICES:
            return self.async_abort(reason="device_limit")
        for uid, device in devices.items():
            try:
                validate_device(device, points)
            except ValueError:
                return self.async_abort(reason="in_use")
            if device["enabled"] and not authorized(device, points):
                devices[uid] = {**device, "enabled": False}
        if self.config_entry.options.get("review"):
            changes["review"] = review.revised(
                self.config_entry.options,
                points,
                devices,
                reset=reset_review
                or (
                    "panel" in changes and bool(self.config_entry.options.get("panel"))
                ),
            )
        return self.async_create_entry(
            data={**self.config_entry.options, **changes, "devices": devices}
        )

    @property
    def seen(self):
        return self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id, {})

    @property
    def can_map(self):
        return self.mode == DYNET or (
            self.mode == AMX
            and "host" in self.config_entry.data
            and not self.config_entry.data.get("diagnostics_only")
            and (
                self.config_entry.options.get("panel")
                or self.config_entry.data.get("transport") == "webconsole"
            )
        )

    async def async_step_init(self, user_input=None):
        if self.mode in (DEMO, LISTEN):
            return self.async_abort(reason="no_options")
        self.initial = (self.config_entry.data, self.config_entry.options)
        items = ["select"]
        if self.config_entry.data.get("diagnostics_only"):
            items.insert(0, "web_enable")
        if self.can_map and self.config_entry.data.get("transport") != "webconsole":
            items.insert(0, "learn")
        if self.mode == AMX:
            items.append("devices")
        if self.can_map and self.seen.keys() - self.points.keys():
            items.append("observe")
        if self.can_map and any("proposal" in v for v in self.points.values()):
            items.append("enable")
        if self.mode == DYNET and any(
            p["type"] == "dimmer" for p in self.points.values()
        ):
            items.append("read_levels")
        items.append("files")
        if self.points:
            items.append("tools")
        if self.mode == AMX and self.config_entry.data.get("transport") != "webconsole":
            items.append("panel" if "host" in self.config_entry.data else "connect")
            if "host" not in self.config_entry.data:
                items.append("webconsole")
        return self.async_show_menu(step_id="init", menu_options=items)

    def _can_verify(self):
        hub = getattr(self.config_entry, "runtime_data", None)
        return (
            not self.stale
            and self.config_entry.data.get("diagnostics_only")
            and hub
            and not hub._suspended
            and not getattr(getattr(hub, "learning_session", None), "source", None)
        )

    async def async_step_web_enable(self, user_input=None):
        """Check status explicitly, never enable a point as a side effect."""
        if not self._can_verify():
            return self.async_abort(reason="finish_learning")
        errors = {}
        if user_input is not None:
            data = dict(self.config_entry.data)
            data.pop("diagnostics_only")
            if user_input.get("username") or user_input.get("password"):
                if (
                    not data["https"]
                    or not user_input.get("username")
                    or not user_input.get("password")
                ):
                    errors["base"] = "web_auth"
                else:
                    data.update(
                        username=user_input["username"], password=user_input["password"]
                    )
            if not errors:
                try:
                    await self.hass.async_add_executor_job(
                        webconsole.status, data, data["probe"]
                    )
                except webconsole.WebError as exc:
                    errors["base"] = "web_auth" if str(exc) == "web_basic" else str(exc)
                else:
                    if not self._can_verify():
                        return self.async_abort(reason="finish_learning")
                    self.hass.config_entries.async_update_entry(
                        self.config_entry, data=data
                    )
                    return self.async_create_entry(data=dict(self.config_entry.options))
        fields = {}
        if self.config_entry.data["https"]:
            fields[vol.Optional("username")] = vol.All(str, vol.Length(max=256))
            fields[vol.Optional("password")] = selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            )
        return self.async_show_form(
            step_id="web_enable", data_schema=vol.Schema(fields), errors=errors
        )

    async def async_step_read_levels(self, user_input=None):
        if user_input is not None:
            hub = getattr(self.config_entry, "runtime_data", None)
            if not hub or self.stale:
                return self.async_abort(reason="changed")
            try:
                count = await hub.refresh_dynet()
            except HomeAssistantError:
                return self.async_abort(reason="read_unavailable")
            return self.async_abort(
                reason="read_complete", description_placeholders={"count": str(count)}
            )
        return self.async_show_form(
            step_id="read_levels",
            data_schema=vol.Schema({}),
            description_placeholders={"limit": str(DYNET_REFRESH_LIMIT)},
        )

    async def async_step_connect(self, user_input=None):
        errors = {}
        if user_input is not None:
            if self.stale:
                return self.async_abort(reason="changed")
            try:
                host, port = endpoint(user_input["host"], AMX)
            except ValueError:
                errors["host"] = "invalid_host"
            else:
                uid = f"{host}:{port}"
                manager = self.hass.config_entries
                if "host" in self.config_entry.data or any(
                    e.unique_id == uid for e in manager.async_entries(DOMAIN)
                ):
                    return self.async_abort(reason="already_configured")
                manager.async_update_entry(
                    self.config_entry,
                    data={"mode": AMX, "host": host, "port": port},
                    unique_id=uid,
                    title=f"AMX NetLinx · {host}",
                )
                return self.async_create_entry(data=dict(self.config_entry.options))
        return self.async_show_form(
            step_id="connect",
            data_schema=vol.Schema({vol.Required("host"): str}),
            errors=errors,
        )

    async def async_step_upload(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                result = await self.hass.async_add_executor_job(
                    batch.load_file, self.hass, user_input["file"], self.mode
                )
            except (ValueError, OSError, KeyError, LookupError):
                errors["file"] = "invalid_profile"
            else:
                if isinstance(result, batch.Source):
                    if self.config_entry.data.get("transport") == "webconsole":
                        device = self.config_entry.data["device"]
                        if device in result.panels:
                            return await self._preview(
                                result.panels[device], result.skipped
                            )
                        errors["file"] = "invalid_profile"
                    else:
                        self.inventory = result
                        return await self.async_step_source_panel()
                else:
                    return await self._preview(*result)
        accept = ".csv,.xml,.xma,.zip,.axs,.axi" if self.mode == AMX else ".csv"
        return self.async_show_form(
            step_id="upload",
            data_schema=vol.Schema(
                {
                    vol.Required("file"): selector.FileSelector(
                        selector.FileSelectorConfig(accept=accept)
                    )
                }
            ),
            description_placeholders={"formats": accept},
            errors=errors,
        )

    async def async_step_source_panel(self, user_input=None):
        panels = self.inventory.panels
        if user_input is not None:
            return await self._preview(
                panels[int(user_input["source_panel"])], self.inventory.skipped
            )
        choices = [
            {"value": str(number), "label": f"{number} · {len(items)}"}
            for number, items in sorted(panels.items())
        ]
        return self.async_show_form(
            step_id="source_panel",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        "source_panel",
                        default=choices[0]["value"]
                        if len(choices) == 1
                        else vol.UNDEFINED,
                    ): choose(choices)
                }
            ),
            description_placeholders={
                "count": str(len(choices)),
                "skipped": str(self.inventory.skipped),
            },
        )

    async def async_step_observe(self, user_input=None):
        return await self._preview(batch.observations(self.seen, self.points), 0)

    async def _preview(self, incoming, skipped):
        try:
            self.candidates = batch.merge(self.points, incoming)
        except ValueError:
            return self.async_abort(reason="limit")
        self.duplicates = len(incoming) - len(self.candidates)
        self.skipped = skipped
        return await self.async_step_preview()

    async def async_step_preview(self, user_input=None):
        if user_input is not None:
            ignore = set(user_input.get("exclude", []))
            add = {k: v for k, v in self.candidates.items() if k not in ignore}
            if not add:
                return self.async_abort(reason="unchanged")
            return self.save(points={**self.points, **add})
        fields = {}
        if self.candidates:
            fields[vol.Optional("exclude")] = many(self.candidates)
        return self.async_show_form(
            step_id="preview",
            data_schema=vol.Schema(fields),
            description_placeholders={
                "new": str(len(self.candidates)),
                "duplicates": str(self.duplicates),
                "skipped": str(self.skipped),
                "pending": str(sum("proposal" in v for v in self.candidates.values())),
            },
        )

    async def async_step_enable(self, user_input=None):
        pending = {k: v for k, v in self.points.items() if "proposal" in v}
        if not pending or not self.can_map:
            return self.async_abort(reason="unchanged")
        errors = {}
        if user_input is not None:
            selected = set(user_input["signals"])
            if (
                not selected
                or not selected <= pending.keys()
                or not user_input.get("approve")
            ):
                errors["approve"] = "approve"
            else:
                changes = {k: activated(pending[k]) for k in selected}
                return self.save(points={**self.points, **changes})
        return self.async_show_form(
            step_id="enable",
            data_schema=vol.Schema(
                {
                    vol.Required("signals"): many(pending),
                    vol.Required("approve", default=False): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_panel(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                number = panel_number(user_input)
            except ValueError:
                errors["panel"] = "invalid_panel"
            else:
                if number != self.config_entry.options.get("panel", 0):
                    return self.save(
                        panel=number,
                        devices={}
                        if self.config_entry.options.get("panel")
                        else self.devices,
                        points={}
                        if self.config_entry.options.get("panel")
                        else self.points,
                    )
                return self.async_abort(reason="unchanged")
        default = str(self.config_entry.options.get("panel") or "")
        return self.async_show_form(
            step_id="panel",
            data_schema=vol.Schema({vol.Optional("panel", default=default): str}),
            errors=errors,
        )

    async def async_step_select(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                self.selected = normalize(user_input["signal"], self.mode)
            except ValueError:
                errors["signal"] = "invalid_signal"
            else:
                return await self.async_step_name()
        seen, points = self.seen, self.points
        picks = [
            {"label": f"＋ {key} · ×{seen[key]}", "value": key}
            for key in reversed(seen)
            if key not in points
        ]
        for key, item in points.items():
            marker = (
                "✓" if item["type"] in WRITES else "○" if "proposal" in item else "◦"
            )
            picks.append(
                {
                    "label": f"{marker} {batch.label(key, item)} · ×{seen.get(key, 0)}",
                    "value": key,
                }
            )
        field = choose(picks, True) if picks else str
        return self.async_show_form(
            step_id="select",
            description_placeholders={
                k: str(v) for k, v in batch.coverage(points, seen).items()
            },
            data_schema=vol.Schema({vol.Required("signal"): field}),
            errors=errors,
        )

    async def async_step_name(self, user_input=None):
        errors = {}
        key = self.selected
        types = TYPES[key.split()[0]]
        current = self.points.get(key, {})
        if user_input is not None:
            role = user_input.get("role", types[0])
            name = user_input["name"].strip()
            if role not in types or not valid_label(name, 75):
                errors["base"] = "invalid_item"
            elif role in WRITES and self.can_map and not user_input.get("approve"):
                errors["approve"] = "approve"
            elif role == "number":
                self.level_name = name
                return await self.async_step_limits()
            else:
                item = {"name": name, "type": role}
                if current.get("room"):
                    item["room"] = current["room"]
                if role == current.get("type") and "proposal" in current:
                    item["proposal"] = current["proposal"]
                return self.save(
                    points={
                        **self.points,
                        key: item if self.can_map else readonly(key, item),
                    }
                )
        fields = {vol.Required("name", default=current.get("name", "")): str}
        if len(types) > 1:
            fields[vol.Required("role", default=current.get("type", types[0]))] = (
                choose(list(types), translation="role")
            )
        if self.can_map:
            fields[vol.Required("approve", default=False)] = bool
        return self.async_show_form(
            step_id="name" if self.can_map else "prepare",
            description_placeholders={"signal": key},
            data_schema=vol.Schema(fields),
            errors=errors,
        )

    async def async_step_prepare(self, user_input=None):
        return await self.async_step_name(user_input)

    async def async_step_limits(self, user_input=None):
        errors = {}
        if user_input is not None:
            low, high = user_input["min"], user_input["max"]
            if (
                0 <= low < high <= 255
                and float(low).is_integer()
                and float(high).is_integer()
            ):
                key = self.selected
                item = {
                    "type": "number",
                    "name": self.level_name,
                    "min": int(low),
                    "max": int(high),
                }
                if room := self.points.get(key, {}).get("room"):
                    item["room"] = room
                return self.save(
                    points={
                        **self.points,
                        key: item if self.can_map else readonly(key, item),
                    }
                )
            errors["base"] = "invalid_range"
        current = self.points.get(self.selected, {})
        spec = current.get("proposal", current)
        field = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=255, step=1, mode=selector.NumberSelectorMode.BOX
            )
        )
        return self.async_show_form(
            step_id="limits",
            data_schema=vol.Schema(
                {
                    vol.Required(k, default=spec.get(k, vol.UNDEFINED)): field
                    for k in ("min", "max")
                }
            ),
            errors=errors,
        )

    async def async_step_remove(self, user_input=None):
        points = self.points
        if user_input is not None:
            points.pop(user_input["signal"], None)
            return self.save(points=points)
        items = [
            {"value": k, "label": v["name"] + " · " + k} for k, v in points.items()
        ]
        return self.async_show_form(
            step_id="remove",
            data_schema=vol.Schema({vol.Required("signal"): choose(items)}),
        )

    async def async_step_lock(self, user_input=None):
        if user_input is not None:
            return self.save(
                points={k: readonly(k, v) for k, v in self.points.items()},
                devices={
                    uid: {**d, "enabled": False} for uid, d in self.devices.items()
                },
            )
        return self.async_show_form(step_id="lock", data_schema=vol.Schema({}))
