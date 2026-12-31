"""Read explicit TPanel XML page addresses as unapproved mapping candidates.

Field reference: TheLord45/tpanel at fe76ed14, src/tbutton.cpp and tbutton.h.
Only cleartext UTF-8 pages or a ZIP of those pages are accepted.
"""

from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile
from zlib import error as ZlibError

_MIB = 1024 * 1024
_GENERAL = {"general", "multi-state general", "multigeneral"}
_BARS = {"bargraph", "multi-state bargraph", "multibargraph"}
SENSITIVE = re.compile(
    r"(?<![a-z])(?:pass(?:word|code)|user ?name|credentials?|secret|token|pin|"
    r"licen[cs]e|(?:private |api )?key|protected|encrypted)(?![a-z])"
    r"|סיסמ[אה]|רישיון|שם משתמש|קוד אישי",
    re.IGNORECASE,
)


class _Tree(ET.TreeBuilder):
    """Reject DTDs before entity processing and bound the in-memory tree."""

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.nodes = 0

    def doctype(self, name, pubid, system):
        raise ValueError("DOCTYPE is unsupported")

    def start_ns(self, prefix, uri):
        raise ValueError("XML namespaces are unsupported")

    def start(self, tag, attrs):
        self.depth += 1
        self.nodes += 1
        if self.depth > 32 or self.nodes > 40000:
            raise ValueError("Page too complex")
        return super().start(tag, attrs)

    def end(self, tag):
        self.depth -= 1
        return super().end(tag)


def _documents(raw):
    if not raw or len(raw) > 4 * _MIB:
        raise ValueError("Invalid upload size")
    if not raw.startswith(b"PK\x03\x04"):
        if len(raw) > _MIB:
            raise ValueError("Page too large")
        yield raw
        return

    if raw.count(b"PK\x01\x02") > 256:
        raise ValueError("Too many pages")
    total = 0
    with ZipFile(BytesIO(raw)) as archive:
        if len(archive.infolist()) > 256:
            raise ValueError("Too many pages")
        for file in archive.infolist():
            path = file.filename.replace("\\", "/")
            total += file.file_size
            if (
                file.flag_bits & 1
                or file.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                or path.startswith("/")
                or ".." in path.split("/")
                or file.file_size > _MIB
                or total > 8 * _MIB
            ):
                raise ValueError("Unsupported ZIP entry")
            if (
                file.is_dir()
                or path.startswith("__MACOSX/")
                or path.endswith(".DS_Store")
            ):
                continue
            if not path.lower().endswith((".xml", ".xma")):
                raise ValueError("Expected only page files")
            # Never extract paths, resolve links or open nested archives.
            with archive.open(file) as stream:
                yield stream.read(_MIB + 1)


def _page(document):
    text = document.decode("utf-8-sig")
    if "\x00" in text or "<!DOCTYPE" in text:
        raise ValueError("Unsupported page encoding or declaration")
    root = ET.fromstring(text, parser=ET.XMLParser(target=_Tree()))
    if root.tag == "root":
        if len(root) != 1:
            raise ValueError("Expected a single page")
        root = root[0]
    if root.tag != "page" or root.get("type") not in ("page", "subpage"):
        raise ValueError("Expected TPanel page")
    return root


def _label(text):
    name = " ".join((text or "").split())
    if not name.isprintable() or SENSITIVE.search(name):
        return None
    return name


def _field(button, tag, default=""):
    fields = button.findall(tag)
    if not fields:
        return default
    if len(fields) != 1 or len(fields[0]):
        raise ValueError("Ambiguous field")
    return (fields[0].text or "").strip()


def _address(button, channel):
    if channel:
        kind, port, code, limit = "channel", "cp", "ch", 3957
    else:
        kind, port, code, limit = "level", "lp", "lv", 13
    # TPanel defaults omitted ports to one. Port zero is panel-local.
    p, n = _field(button, port, "1"), _field(button, code)
    if not all(x.isascii() and x.isdecimal() and len(x) <= 5 for x in (p, n)):
        return None
    if 1 <= int(p) <= 21 and 1 <= int(n) <= limit:
        return f"{kind} {int(p)} {int(n)}"
    return None


def _candidate(button, page, channel):
    # Do not turn composite, protected or panel-local actions into presses.
    if page is None or any(
        button.find(tag) is not None
        for tag in ("pf", "ep", "er", "cm", "op", "vt", "pc")
    ):
        return None
    if any(_field(button, tag, "0") != "0" for tag in ("hd", "da", "pp")):
        return None
    if channel and _field(button, "fb") not in ("", "none", "channel", "momentary"):
        return None
    label = _label(_field(button, "na"))
    if label == "":
        labels = {_label(node.text) for node in button.findall("sr/te")} - {""}
        if len(labels) != 1:
            return None
        label = labels.pop()
    if not label:
        return None
    return page, label, "button" if channel else "value"


def _point(page, label, role):
    # Compare full labels before shortening them for HA.
    prefix = page[: max(0, 72 - len(label))]
    name = f"{prefix} · {label}" if prefix else label[:75]
    return {"name": name, "type": role}


def parse_pages(raw: bytes) -> tuple[dict[str, dict], int]:
    """Return unique candidates and the count of unrepresented button rows."""
    points = {}
    blocked = set()
    rows = 0
    try:
        for document in _documents(raw):
            page = _page(document)
            title = _label(_field(page, "name"))
            for button in page.findall("button"):
                rows += 1
                kind = button.get("type", "").lower()
                if kind not in _GENERAL | _BARS:
                    continue
                channel = kind in _GENERAL
                key = _address(button, channel)
                if not key or key in blocked:
                    continue
                item = _candidate(button, title, channel)
                if not item or (key in points and points[key] != item):
                    # A later matching label cannot restore a conflicting address.
                    points.pop(key, None)
                    blocked.add(key)
                    continue
                points[key] = item
    except (
        ET.ParseError,
        BadZipFile,
        EOFError,
        OSError,
        RuntimeError,
        ZlibError,
        ValueError,
    ):
        raise ValueError("Invalid panel file") from None
    if not 1 <= len(points) <= 512:
        raise ValueError("Expected 1 to 512 supported addresses")
    return {key: _point(*item) for key, item in points.items()}, rows - len(points)
