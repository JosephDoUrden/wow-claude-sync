"""Shared helpers: configuration, WoW paths and a small Lua table parser.

Everything here uses only the Python standard library.
"""
from __future__ import annotations

import glob
import json
import math
import os
import re
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT, "config.json")
DATA_DIR = os.path.join(ROOT, "data")
# WCS_DB_PATH points the companion at another game database (tests use a small one).
DB_PATH = os.environ.get("WCS_DB_PATH") or os.path.join(DATA_DIR, "wow.sqlite")
WEB_DIR = os.path.join(ROOT, "web")
TOC_PATH = os.path.join(ROOT, "addon", "ClaudeSync", "ClaudeSync.toc")
UNKNOWN_VERSION = "0.0.0+unknown"

DEFAULTS = {
    "wow_path": r"C:\Program Files (x86)\World of Warcraft",
    "flavour": "_forever_",
    "port": 8137,
}


def addon_version(toc_path: str = TOC_PATH) -> str:
    """The project version: the `## Version:` line of the add-on's .toc, the single place it is written."""
    try:
        with open(toc_path, encoding="utf-8-sig") as fh:
            for line in fh:
                m = re.match(r"##\s*Version\s*:\s*(\S+)", line)
                if m:
                    return m.group(1)
    except (OSError, ValueError):  # missing or unreadable file
        pass
    return UNKNOWN_VERSION


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8-sig") as fh:
            cfg.update(json.load(fh))
    env = os.environ.get("WCS_WOW_PATH")
    if env:
        cfg["wow_path"] = env
    flavour = os.environ.get("WCS_FLAVOUR")
    if flavour:
        cfg["flavour"] = flavour
    return cfg


def game_dir(cfg: dict | None = None) -> str:
    cfg = cfg or load_config()
    return os.path.join(cfg["wow_path"], cfg["flavour"])


def addons_dir(cfg: dict | None = None) -> str:
    return os.path.join(game_dir(cfg), "Interface", "AddOns")


def snapshot_age(data, mtime: float | None = None, now: float | None = None) -> int | None:
    """Seconds since the snapshot was saved: its own `time` field when that is a finite number, else the file's
    modification time, else None. The game writes the file only on /reload, logout or exit."""
    t = data.get("time") if isinstance(data, dict) else None
    if not (isinstance(t, (int, float)) and math.isfinite(t)):
        t = mtime
    if t is None:
        return None
    return int((time.time() if now is None else now) - t)


def age_text(seconds: int | None) -> str:
    """'just now', '3 min ago', '1 hour ago', '2 days ago'."""
    if seconds is None:
        return "age unknown"
    for size, unit in ((86400, "day"), (3600, "hour")):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'' if n == 1 else 's'} ago"
    return f"{seconds // 60} min ago" if seconds >= 60 else "just now"


def saved_variables(cfg: dict | None = None) -> list[dict]:
    """Every character that has a ClaudeSync SavedVariables file, newest first."""
    base = os.path.join(game_dir(cfg), "WTF", "Account")
    out = []
    for path in glob.glob(os.path.join(base, "*", "*", "*", "SavedVariables", "ClaudeSync.lua")):
        parts = path.split(os.sep)
        folder, realm = parts[-3], parts[-4]
        # Classic clients use <Realm>\<Name>; WoW Forever uses <realm id>\<Name>-<Realm>.
        name = folder
        if "-" in folder:
            name, realm = folder.split("-", 1)
        out.append({
            "path": path,
            "account": parts[-5],
            "realm": realm,
            "name": name,
            "mtime": os.path.getmtime(path),
        })
    out.sort(key=lambda c: c["mtime"], reverse=True)
    return out


def read_character(path: str) -> dict:
    with open(path, encoding="utf-8", errors="replace") as fh:
        return parse_lua(fh.read()).get("ClaudeSyncDB") or {}


def parse_lua(src: str) -> dict:
    """Parse a WoW SavedVariables file (assignments of Lua literals) into Python values.

    Tables with only consecutive integer keys (or no keys at all) become lists.
    """
    pos = 0
    n = len(src)

    def ws():
        nonlocal pos
        while pos < n:
            if src[pos].isspace():
                pos += 1
            elif src.startswith("--", pos):
                e = src.find("\n", pos)
                pos = n if e < 0 else e + 1
            else:
                break

    def string():
        nonlocal pos
        q = src[pos]
        pos += 1
        out = []
        while src[pos] != q:
            c = src[pos]
            if c == "\\":
                pos += 1
                c = src[pos]
                if c.isdigit():
                    m = re.match(r"\d{1,3}", src[pos:pos + 3])
                    out.append(chr(int(m.group())))
                    pos += len(m.group())
                    continue
                out.append({"n": "\n", "t": "\t", "r": "\r"}.get(c, c))
            else:
                out.append(c)
            pos += 1
        pos += 1
        return "".join(out)

    num_re = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?")
    key_re = re.compile(r"([A-Za-z_]\w*)\s*=")

    def value():
        nonlocal pos
        ws()
        c = src[pos]
        if c in "\"'":
            return string()
        if c == "{":
            return table()
        m = num_re.match(src, pos)
        if m:
            pos = m.end()
            return float(m.group()) if m.group(1) or m.group(2) else int(m.group())
        for word, v in (("true", True), ("false", False), ("nil", None)):
            if src.startswith(word, pos):
                pos += len(word)
                return v
        raise ValueError(f"unexpected input at {pos}: {src[pos:pos + 30]!r}")

    def table():
        nonlocal pos
        pos += 1
        d, arr = {}, []
        while True:
            ws()
            if src[pos] == "}":
                pos += 1
                break
            if src[pos] == "[":
                pos += 1
                k = value()
                ws(); pos += 1  # ]
                ws(); pos += 1  # =
                d[k] = value()
            else:
                m = key_re.match(src, pos)
                if m:
                    pos = m.end()
                    d[m.group(1)] = value()
                else:
                    arr.append(value())
            ws()
            if pos < n and src[pos] in ",;":
                pos += 1
        if not d and not arr:
            return []
        if d and not arr and all(isinstance(k, int) for k in d):
            keys = sorted(d)
            if keys == list(range(1, len(keys) + 1)):
                return [d[k] for k in keys]
            return d
        if arr and not d:
            return arr
        for i, v in enumerate(arr, 1):
            d[i] = v
        return d

    result = {}
    while True:
        ws()
        if pos >= n:
            break
        m = key_re.match(src, pos)
        if not m:
            raise ValueError(f"expected an assignment at {pos}: {src[pos:pos + 30]!r}")
        pos = m.end()
        result[m.group(1)] = value()
    return result
