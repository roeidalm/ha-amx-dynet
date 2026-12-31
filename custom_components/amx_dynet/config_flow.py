"""Simple connection first. Bind named entities only after identifying a signal."""

from ipaddress import IPv4Address, IPv4Network

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import AMX, DEMO, DOMAIN, DYNET, LISTEN, TYPES, normalize

NETWORKS = [IPv4Network(i) for i in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def endpoint(value, mode):
    host, colon, port = value.strip().partition(":")
    address = IPv4Address(host)
    if not any(address in network for network in NETWORKS):
        raise ValueError
    port = int(port) if colon else (1319 if mode == AMX else 12345)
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


def panel_number(data):
    raw = str(data.get("panel", "")).strip()
    if not raw:
        return 0
    number = int(raw)
    if not 10000 <= number <= 19999:
        raise ValueError
    return number


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        return self.async_show_menu(
            step_id="user", menu_options=[AMX, DYNET, LISTEN, DEMO]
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
            fields[vol.Optional("panel")] = str
        if data is not None:
            host = data["host"].strip()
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


class Options(config_entries.OptionsFlow):
    selected = None

    @property
    def points(self):
        return dict(self.config_entry.options.get("points", {}))

    @property
    def mode(self):
        return self.config_entry.data["mode"]

    def save(self, **changes):
        return self.async_create_entry(data={**self.config_entry.options, **changes})

    async def async_step_init(self, user_input=None):
        if self.mode in (DEMO, LISTEN):
            return self.async_abort(reason="no_options")
        items = ["panel"] if self.mode == AMX else []
        if self.mode != AMX or self.config_entry.options.get("panel"):
            items.insert(0, "select")
        if self.points:
            items += ["remove", "lock"]
        return self.async_show_menu(step_id="init", menu_options=items)

    async def async_step_panel(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                number = panel_number(user_input)
            except ValueError:
                errors["panel"] = "invalid_panel"
            else:
                if number != self.config_entry.options.get("panel", 0):
                    self.hass.data[DOMAIN][self.config_entry.entry_id].clear()
                    return self.save(panel=number, points={})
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
        seen = self.hass.data[DOMAIN][self.config_entry.entry_id]
        picks = [
            {"label": f"{key}  (×{seen[key]})", "value": key} for key in reversed(seen)
        ]
        field = choose(picks, True) if picks else str
        return self.async_show_form(
            step_id="select",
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
            if role not in types or not 1 <= len(name) <= 75:
                errors["base"] = "invalid_item"
            elif role in ("button", "dimmer") and not user_input.get("approve"):
                errors["approve"] = "approve"
            else:
                return self.save(
                    points={**self.points, key: {"name": name, "type": role}}
                )
        fields = {vol.Required("name", default=current.get("name", "")): str}
        if len(types) > 1:
            fields[vol.Required("role", default=current.get("type", types[0]))] = (
                choose(list(types), translation="role")
            )
        fields[vol.Required("approve", default=False)] = bool
        return self.async_show_form(
            step_id="name",
            description_placeholders={"signal": key},
            data_schema=vol.Schema(fields),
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
                points={
                    k: v
                    for k, v in self.points.items()
                    if v["type"] not in ("button", "dimmer")
                }
            )
        return self.async_show_form(step_id="lock", data_schema=vol.Schema({}))
