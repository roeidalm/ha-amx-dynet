"""Local mapping backup. No filesystem export or server-side archive."""

from datetime import timedelta
from secrets import token_urlsafe
from time import monotonic

from aiohttp import web
from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.components.http import KEY_HASS, KEY_HASS_USER, HomeAssistantView
from homeassistant.components.http.auth import async_sign_path

from .backup import parse_backup
from .const import DOMAIN
from .profile import MAX_BYTES

REGISTERED = f"{DOMAIN}_download_registered"
LIFETIME = 120


class Download(HomeAssistantView):
    url = f"/api/{DOMAIN}/mapping/{{entry_id}}/{{ticket}}"
    name = f"api:{DOMAIN}:mapping"
    requires_auth = True

    async def get(self, request, entry_id, ticket):
        if not request[KEY_HASS_USER].is_admin:
            raise web.HTTPForbidden
        entry = request.app[KEY_HASS].config_entries.async_get_entry(entry_id)
        if not entry or entry.domain != DOMAIN:
            raise web.HTTPNotFound
        hub = getattr(entry, "runtime_data", None)
        record = getattr(hub, "download", None)
        if not record or ticket != record[0] or monotonic() >= record[1]:
            raise web.HTTPNotFound
        hub.download = None
        return web.Response(
            body=record[2],
            content_type="application/json",
            headers={
                "Content-Disposition": 'attachment; filename="amx-dynet-mapping.json"',
                "Cache-Control": "private, no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            },
        )


def register(hass):
    if hass.http and not hass.data.get(REGISTERED):
        hass.http.register_view(Download())
        hass.data[REGISTERED] = True


def prepare_download(hass, entry, raw):
    """One outstanding admin download per loaded connection."""
    if not hass.data.get(REGISTERED) or not (
        hub := getattr(entry, "runtime_data", None)
    ):
        return None
    ticket = token_urlsafe(24)
    path = Download.url.format(entry_id=entry.entry_id, ticket=ticket)
    url = async_sign_path(hass, path, timedelta(seconds=LIFETIME))
    hub.download = (ticket, monotonic() + LIFETIME, raw)

    def forget():
        if hub.download and hub.download[0] == ticket:
            hub.download = None

    hass.loop.call_later(LIFETIME, forget)
    return url


def read_backup(hass, upload, mode):
    with process_uploaded_file(hass, upload) as path:
        with path.open("rb") as stream:
            return parse_backup(stream.read(MAX_BYTES + 1), mode)
