"""Small options screens for device composition, learning and portable backups."""

from secrets import token_hex

from homeassistant.helpers import selector
import voluptuous as vol

from . import backup, batch, transfer
from .const import AMX, normalize, readonly
from .suggest import suggest_devices
from .devices import FEEDBACK, INDICATORS, PAIRS, REQUIRED, compatible, validate_device


def select(items, *, translation=None):
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=items,
            mode=selector.SelectSelectorMode.DROPDOWN,
            **({"translation_key": translation} if translation else {}),
        )
    )


def activated(item):
    if "proposal" not in item:
        return item
    return {**{k: v for k, v in item.items() if k != "proposal"}, **item["proposal"]}


def valid_label(value, length, *, optional=False):
    return (
        isinstance(value, str)
        and (optional or bool(value))
        and value.isprintable()
        and len(value) <= length
    )


class Management:
    @property
    def devices(self):
        return dict(self.config_entry.options.get("devices", {}))

    async def async_step_files(self, user_input=None):
        items = ["upload", "restore"]
        if self.points:
            items.insert(0, "export")
        return self.async_show_menu(step_id="files", menu_options=items)

    async def async_step_export(self, user_input=None):
        if user_input is not None:
            return self.async_abort(reason="export_done")
        if self.stale:
            return self.async_abort(reason="changed")
        try:
            data = await self.hass.async_add_executor_job(
                backup.dump_backup, self.mode, self.points, self.devices
            )
        except ValueError:
            return self.async_abort(reason="check_labels")
        # The mappings may have changed while the executor built the file.
        if self.stale:
            return self.async_abort(reason="changed")
        url = transfer.prepare_download(self.hass, self.config_entry, data)
        if url:
            return self.async_show_form(
                step_id="export",
                data_schema=vol.Schema({}),
                description_placeholders={
                    "url": url,
                    "count": str(len(self.points)),
                    "devices": str(len(self.devices)),
                },
            )
        return self.async_show_form(
            step_id="copy",
            data_schema=vol.Schema(
                {
                    vol.Optional("json", default=data.decode()): selector.TextSelector(
                        selector.TextSelectorConfig(multiline=True)
                    )
                }
            ),
        )

    async def async_step_copy(self, user_input=None):
        return self.async_abort(reason="export_done")

    async def async_step_restore(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                points, devices = await self.hass.async_add_executor_job(
                    transfer.read_backup, self.hass, user_input["file"], self.mode
                )
                if not points:
                    raise ValueError
            except (ValueError, OSError, LookupError):
                errors["file"] = "invalid_backup"
            else:
                self.restore_points = points
                self.restore_devices = devices
                return await self.async_step_replace()
        return self.async_show_form(
            step_id="restore",
            data_schema=vol.Schema(
                {
                    vol.Required("file"): selector.FileSelector(
                        selector.FileSelectorConfig(accept=".json")
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_replace(self, user_input=None):
        if user_input is not None:
            if not user_input.get("confirm"):
                return self.async_abort(reason="unchanged")
            # Retain stable IDs on matching profiles only. Never grant rights on restore.
            restored = {}
            for uid, item in self.restore_devices.items():
                existing = self.devices.get(uid)
                if existing and (
                    existing["kind"] != item["kind"]
                    or existing["links"] != item["links"]
                ):
                    uid = token_hex(6)
                restored[uid] = item
            return self.save(
                points=self.restore_points, devices=restored, reset_review=True
            )
        return self.async_show_form(
            step_id="replace",
            data_schema=vol.Schema({vol.Required("confirm", default=False): bool}),
            description_placeholders={
                "old": str(len(self.points)),
                "new": str(len(self.restore_points)),
                "previous": str(len(self.devices)),
                "devices": str(len(self.restore_devices)),
            },
        )

    async def async_step_learn(self, user_input=None):
        hub = getattr(self.config_entry, "runtime_data", None)
        if not hub or hub.status != "ready" or not hub.writer:
            return self.async_abort(reason="not_ready")
        errors = {}
        if user_input is not None:
            try:
                self.detected = hub.learner.candidates(self.mark, hub.writer)
            except ValueError:
                errors["base"] = "expired"
            else:
                if self.detected:
                    return await self.async_step_detected()
                errors["base"] = "no_signal"
        self.mark = hub.learner.mark(hub.writer)
        return self.async_show_form(
            step_id="learn", data_schema=vol.Schema({}), errors=errors
        )

    async def async_step_detected(self, user_input=None):
        if user_input is not None:
            self.selected = user_input["signal"]
            if self.selected not in self.detected:
                return self.async_abort(reason="changed")
            return await self.async_step_name()
        picks = []
        for key, (count, changed) in self.detected.items():
            name = self.points.get(key, {}).get("name", "")
            picks.append(
                {
                    "value": key,
                    "label": f"{'Δ' if changed else '='} {name} · {key} · ×{count}",
                }
            )
        return self.async_show_form(
            step_id="detected",
            data_schema=vol.Schema({vol.Required("signal"): select(picks)}),
            description_placeholders={"count": str(len(picks))},
        )

    async def async_step_tools(self, user_input=None):
        items = ["room", "duplicate", "remove"]
        if any(v["type"] in batch.WRITES for v in self.points.values()):
            items.append("lock")
        return self.async_show_menu(step_id="tools", menu_options=items)

    async def async_step_room(self, user_input=None):
        errors = {}
        if user_input is not None:
            room = user_input.get("room", "").strip()
            selection = set(user_input["signals"])
            if (
                not selection
                or not selection <= self.points.keys()
                or not valid_label(room, 50, optional=True)
            ):
                errors["base"] = "invalid_room"
            else:
                points = self.points
                for key in selection:
                    points[key] = {**points[key], "room": room}
                return self.save(points=points)
        return self.async_show_form(
            step_id="room",
            data_schema=vol.Schema(
                {
                    vol.Optional("room"): str,
                    vol.Required("signals"): self.multiple(self.points),
                }
            ),
            errors=errors,
        )

    async def async_step_duplicate(self, user_input=None):
        errors = {}
        if user_input is not None:
            key = user_input["signal"]
            try:
                target = normalize(user_input["target"], self.mode)
                if (
                    target in self.points
                    or key not in self.points
                    or key.split()[0] != target.split()[0]
                ):
                    raise ValueError
            except ValueError:
                errors["target"] = "invalid_target"
            else:
                name = user_input["name"].strip()
                if valid_label(name, 75):
                    return self.save(
                        points={
                            **self.points,
                            target: readonly(
                                target, {**self.points[key], "name": name}
                            ),
                        }
                    )
                errors["name"] = "invalid_item"
        return self.async_show_form(
            step_id="duplicate",
            data_schema=vol.Schema(
                {
                    vol.Required("signal"): select(
                        [
                            {"value": k, "label": batch.label(k, v)}
                            for k, v in self.points.items()
                        ]
                    ),
                    vol.Required("target"): str,
                    vol.Required("name"): str,
                }
            ),
            errors=errors,
        )

    async def async_step_devices(self, user_input=None):
        if self.mode != AMX:
            return self.async_abort(reason="no_options")
        items = ["add_device"]
        self.suggestions = suggest_devices(self.points, self.devices)
        if self.suggestions:
            items.insert(0, "suggest")
        if self.devices:
            items.extend(["edit_device", "clone_device", "delete_device"])
        return self.async_show_menu(step_id="devices", menu_options=items)

    async def async_step_suggest(self, user_input=None):
        proposals = {str(index): item for index, item in enumerate(self.suggestions)}
        if user_input is not None:
            selected = set(user_input["devices"])
            if not selected or not selected <= proposals.keys():
                return self.async_abort(reason="unchanged")
            return self.save(
                devices={
                    **self.devices,
                    **{
                        token_hex(6): {**proposals[i], "enabled": False}
                        for i in sorted(selected)
                    },
                }
            )
        choices = [
            {"value": i, "label": f"{item['name']} · {item['room']} · {item['kind']}"}
            for i, item in proposals.items()
        ]
        return self.async_show_form(
            step_id="suggest",
            data_schema=vol.Schema(
                {
                    vol.Required("devices"): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=choices,
                            mode=selector.SelectSelectorMode.LIST,
                            multiple=True,
                        )
                    )
                }
            ),
            description_placeholders={"count": str(len(choices))},
        )

    async def async_step_add_device(self, user_input=None):
        self.uid = None
        self.original_device = {}
        return await self.async_step_device_name(user_input)

    async def async_step_edit_device(self, user_input=None):
        return await self._pick_device("edit_device", user_input)

    async def async_step_clone_device(self, user_input=None):
        return await self._pick_device("clone_device", user_input)

    async def async_step_delete_device(self, user_input=None):
        return await self._pick_device("delete_device", user_input)

    async def _pick_device(self, step, user_input):
        if user_input is not None:
            uid = user_input["device"]
            devices = self.devices
            if uid not in devices:
                return self.async_abort(reason="changed")
            if step == "delete_device":
                del devices[uid]
                return self.save(devices=devices)
            self.uid = uid if step == "edit_device" else None
            self.original_device = devices[uid]
            return await self.async_step_device_name()
        options = [
            {
                "value": uid,
                "label": f"{'✓' if d['enabled'] else '○'} {d['name']} · {d['room']} · {d['kind']}",
            }
            for uid, d in self.devices.items()
        ]
        return self.async_show_form(
            step_id=step,
            data_schema=vol.Schema({vol.Required("device"): select(options)}),
        )

    async def async_step_device_name(self, user_input=None):
        source = self.original_device
        errors = {}
        if user_input is not None:
            kind = source.get("kind", user_input.get("kind"))
            name = user_input["name"].strip()
            room = user_input.get("room", "").strip()
            if (
                not valid_label(name, 75)
                or not valid_label(room, 50, optional=True)
                or kind not in REQUIRED
            ):
                errors["base"] = "invalid_item"
            else:
                self.draft = {"name": name, "room": room, "kind": kind}
                return await self.async_step_wire()
        fields = {}
        if not source:
            fields[vol.Required("kind")] = select(list(REQUIRED), translation="kind")
        fields[
            vol.Required("name", default=source.get("name", "") if self.uid else "")
        ] = str
        fields[vol.Optional("room", default=source.get("room", ""))] = str
        return self.async_show_form(
            step_id="device_name", data_schema=vol.Schema(fields), errors=errors
        )

    async def async_step_wire(self, user_input=None):
        kind = self.draft["kind"]
        errors = {}
        points = self.points
        if user_input is not None:
            enabled = bool(self.can_map and user_input.get("approve"))
            links = {
                k: v for k, v in user_input.items() if k != "approve" and v and v != "-"
            }
            device = {**self.draft, "links": links, "enabled": enabled}
            try:
                validate_device(device, points)
            except ValueError:
                errors["base"] = "wiring"
            else:
                if enabled:
                    for slot, key in links.items():
                        if slot not in FEEDBACK:
                            points[key] = activated(points[key])
                devices = self.devices
                uid = self.uid
                if uid and self.original_device["links"] != links:
                    del devices[uid]
                    uid = None
                devices[uid or token_hex(6)] = device
                return self.save(points=points, devices=devices)
        buttons = [k for k, v in points.items() if compatible("on", k, v)]
        needed = sum(s not in FEEDBACK and s != "target" for s in REQUIRED[kind])
        if len(buttons) < needed:
            return self.async_abort(
                reason="need_buttons", description_placeholders={"count": str(needed)}
            )
        fields = {}
        prior = self.original_device["links"] if self.uid else {}
        slots = [*REQUIRED[kind]]
        for pair in PAIRS.get(kind, ()):
            slots.extend(pair)
        for slot in slots:
            required = slot in REQUIRED[kind] and slot not in INDICATORS
            picks = [
                {"value": k, "label": batch.label(k, v)}
                for k, v in points.items()
                if compatible(slot, k, v)
            ]
            if not picks and required:
                return self.async_abort(reason="need_temperature")
            if not picks:
                continue
            marker = vol.Required if required else vol.Optional
            if not required:
                picks.insert(0, {"value": "-", "label": "—"})
            fields[marker(slot, default=prior.get(slot, vol.UNDEFINED))] = select(picks)
        if self.can_map:
            fields[vol.Required("approve", default=False)] = bool
        return self.async_show_form(
            step_id="wire", data_schema=vol.Schema(fields), errors=errors
        )
