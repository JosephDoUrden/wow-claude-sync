"""Icon support without shipping any Blizzard artwork in this repository.

- The add-on records icon file IDs (or texture paths on older clients).
- `python companion/icons.py` downloads the public list of interface file IDs from wago.tools once and
  keeps only the icons: data/icons.json, {file ID: icon name}.
- The server serves /icon/<name>.jpg, fetching each image from Wowhead's icon CDN the first time and caching
  it in data/icon-cache/. Only icon names are ever sent; nothing about the character leaves the machine.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import threading
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA_DIR  # noqa: E402

MANIFEST_URL = "https://wago.tools/db2/ManifestInterfaceData/csv"
ICON_URL = "https://wow.zamimg.com/images/wow/icons/large/{}.jpg"
MAP_PATH = os.path.join(DATA_DIR, "icons.json")
CACHE_DIR = os.path.join(DATA_DIR, "icon-cache")
USER_AGENT = "wow-claude-sync (+https://github.com/JosephDoUrden/wow-claude-sync)"
NAME_RE = re.compile(r"^[a-z0-9_\-]{1,100}$")

_map: dict | None = None
_map_mtime = 0.0
_lock = threading.Lock()


def fetch(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def build_map() -> int:
    """Download the manifest and write data/icons.json. Returns the number of icons."""
    text = fetch(MANIFEST_URL, timeout=180).decode("utf-8", "replace")
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        if (row.get("FilePath") or "").lower().rstrip("\\/") == "interface\\icons":
            name = (row.get("FileName") or "").rsplit(".", 1)[0].lower()
            if row.get("ID", "").isdigit() and NAME_RE.match(name):
                out[row["ID"]] = name
    if not out:
        raise RuntimeError("the manifest contained no icons")
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = MAP_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, separators=(",", ":"))
    os.replace(tmp, MAP_PATH)
    return len(out)


def icon_map() -> dict:
    global _map, _map_mtime
    if not os.path.exists(MAP_PATH):
        return {}
    mtime = os.path.getmtime(MAP_PATH)
    with _lock:
        if _map is None or mtime != _map_mtime:
            with open(MAP_PATH, encoding="utf-8") as fh:
                _map = json.load(fh)
            _map_mtime = mtime
        return _map


def name_for(icon) -> str | None:
    """File ID (number) or texture path ("Interface\\Icons\\Spell_Fire_Fire") -> "spell_fire_fire"."""
    if icon is None or icon == "":
        return None
    if isinstance(icon, (int, float)) or (isinstance(icon, str) and icon.isdigit()):
        return icon_map().get(str(int(icon)))
    name = re.split(r"[\\/]", str(icon))[-1].rsplit(".", 1)[0].lower()
    return name if NAME_RE.match(name) else None


def annotate(data):
    """Add "iconName" next to every "icon" field in a character snapshot (in place)."""
    if isinstance(data, dict):
        if "icon" in data:
            n = name_for(data["icon"])
            if n:
                data["iconName"] = n
        for v in data.values():
            annotate(v)
    elif isinstance(data, list):
        for v in data:
            annotate(v)
    return data


def image(name: str) -> bytes | None:
    """Cached icon image, downloaded on first use. None if the name is invalid or unknown."""
    if not NAME_RE.match(name):
        return None
    path = os.path.join(CACHE_DIR, name + ".jpg")
    if os.path.exists(path):
        with open(path, "rb") as fh:
            return fh.read()
    try:
        body = fetch(ICON_URL.format(name), timeout=15)
    except Exception:  # noqa: BLE001 - offline or unknown icon: the dashboard simply shows none
        return None
    if not body.startswith(b"\xff\xd8"):  # not a JPEG
        return None
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp = f"{path}.{threading.get_ident()}.tmp"
    with open(tmp, "wb") as fh:
        fh.write(body)
    os.replace(tmp, path)
    return body


if __name__ == "__main__":
    print(f"icons: {build_map()} written to {MAP_PATH}")
