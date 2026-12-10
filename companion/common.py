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
    """Seconds since the snapshot was saved, never negative: its own `time` field when that is a finite number
    not in the future (the clock may have changed since), else the file's modification time, else None.
    The game writes the file only on /reload, logout or exit."""
    now = time.time() if now is None else now
    t = data.get("time") if isinstance(data, dict) else None
    if not (isinstance(t, (int, float)) and math.isfinite(t)) or (t > now and mtime is not None):
        t = mtime
    if t is None:
        return None
    return max(0, int(now - t))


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


_WS = re.compile(r"(?:[ \t\n\r\f\v]+|--\[(=*)\[.*?\]\1\]|--(?!\[=*\[)[^\r\n]*)*", re.S)
_WS_START = " \t\n\r\f\v-"  # plus "", so end of input takes the slow path
_LONG = re.compile(r"\[(=*)\[")
_RUN = {'"': re.compile(r'[^"\\]*'), "'": re.compile(r"[^'\\]*")}
_DEC = re.compile(r"[0-9]{1,3}")
_ESC = {"n": "\n", "t": "\t", "r": "\r", "a": "\a", "b": "\b", "f": "\f", "v": "\v"}
# Hex, then the non-finite spellings C runtimes print (1.#INF, -1.#IND, inf, -nan(ind)), then decimals.
_NUM = re.compile(r"(-?)(?:0[xX]([0-9a-fA-F]+)|([0-9]+\.#[A-Za-z]+[0-9]*|(?i:inf|nan)(?:\([A-Za-z]*\))?)"
                  r"|((?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?))(?![\w.])")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_FKEY = re.compile(r'\[(?:(-?[0-9]+)|"([^"\\]*)")\][ \t]*=(?!=)')
_KEY = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)")
_WORDS = {"true": True, "false": False, "nil": None}
_MAX_DEPTH = 200


def parse_lua(src: str) -> dict:
    """Parse a WoW SavedVariables file (assignments of Lua literals) into Python values.

    Tables with only consecutive integer keys (or no keys at all) become lists. Non-finite numbers become
    None so the result stays valid JSON. Malformed or truncated input raises ValueError.
    """
    pos = 1 if src.startswith("\ufeff") else 0
    n = len(src)
    depth = 0

    def fail(what):
        raise ValueError(f"{what} at {pos}: {src[pos:pos + 30]!r}")

    def ws():
        nonlocal pos
        if src[pos:pos + 1] not in _WS_START:
            return
        pos = _WS.match(src, pos).end()
        if src.startswith("--", pos):
            fail("unfinished comment")

    def expect(c):
        nonlocal pos
        ws()
        if not src.startswith(c, pos):
            fail(f"expected {c!r}")
        pos += 1

    def string():
        nonlocal pos
        q = src[pos]
        run = _RUN[q]
        m = run.match(src, pos + 1)
        pos = m.end()
        if src.startswith(q, pos):
            pos += 1
            return m.group()
        # Escapes: collect bytes, since the client writes UTF-8 as decimal escapes (\226\128\147 is one dash).
        buf = bytearray(m.group().encode("utf-8", "surrogatepass"))
        while True:
            if pos < n and src[pos] == q:
                pos += 1
                return buf.decode("utf-8", "replace")
            if pos + 1 >= n:
                fail("unfinished string")
            c = src[pos + 1]
            m = _DEC.match(src, pos + 1)
            if m:
                if int(m.group()) > 255:
                    fail("escape too large")
                buf.append(int(m.group()))
                pos = m.end()
            elif c in "\r\n":  # backslash-newline; \r\n and \n\r count as one
                buf.append(10)
                pos += 3 if src[pos + 2:pos + 3] == ("\n" if c == "\r" else "\r") else 2
            else:
                buf += _ESC.get(c, c).encode("utf-8", "surrogatepass")
                pos += 2
            m = run.match(src, pos)
            buf += m.group().encode("utf-8", "surrogatepass")
            pos = m.end()

    def long_string(m):
        nonlocal pos
        close = "]" + m.group(1) + "]"
        e = src.find(close, m.end())
        if e < 0:
            fail("unfinished long string")
        s = re.sub(r"\r\n?|\n\r", "\n", src[m.end():e])
        pos = e + len(close)
        return s[1:] if s.startswith("\n") else s

    def value(key=False):
        nonlocal pos
        ws()
        c = src[pos:pos + 1]
        if c == '"' or c == "'":
            return string()
        if c == "{":
            return table()
        if c == "[":
            m = _LONG.match(src, pos)
            if m:
                return long_string(m)
        m = _NUM.match(src, pos)
        if m:
            pos = m.end()
            sign, hx, odd, dec = m.groups()
            if hx:
                return int(sign + hx, 16)
            if odd:
                v = float(sign + ("inf" if "INF" in odd.upper() else "nan"))
            elif "." in dec or "e" in dec or "E" in dec:
                v = float(m.group())
            else:
                return int(m.group())
            return v if key or v - v == 0 else None  # inf and nan fail v - v == 0
        m = _NAME.match(src, pos)
        if m and m.group() in _WORDS:
            pos = m.end()
            return _WORDS[m.group()]
        fail("unexpected input" if c else "unexpected end of input")

    def table():
        nonlocal pos, depth
        depth += 1
        if depth > _MAX_DEPTH:
            fail("tables nested too deeply")
        pos += 1
        d, arr = {}, []
        while True:
            ws()
            c = src[pos:pos + 1]
            if c == "}":
                pos += 1
                break
            m = _FKEY.match(src, pos) if c == "[" else None
            if m:  # fast path for the client's usual [123] = and ["name"] =
                pos = m.end()
                d[int(m.group(1)) if m.group(1) is not None else m.group(2)] = value()
            elif c == "[" and not _LONG.match(src, pos):
                pos += 1
                k = value(key=True)
                expect("]")
                expect("=")
                if isinstance(k, bool):  # True == 1 in Python; JSON writes these keys as "true"/"false" anyway
                    k = "true" if k else "false"
                elif isinstance(k, float) and k.is_integer():
                    k = int(k)  # Lua treats t[1.0] as t[1]
                elif k is None or isinstance(k, (list, dict)):
                    fail("unsupported table key")
                d[k] = value()
            else:
                m = _KEY.match(src, pos)
                if m:
                    pos = m.end()
                    d[m.group(1)] = value()
                else:
                    arr.append(value())
            ws()
            c = src[pos:pos + 1]
            if c == "," or c == ";":
                pos += 1
            elif c != "}":
                fail("expected ',' or '}'")
        depth -= 1
        if not d and not arr:
            return []
        if d and not arr and all(type(k) is int for k in d):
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
    try:
        while True:
            ws()
            if pos >= n:
                break
            m = _KEY.match(src, pos)
            if not m:
                fail("expected an assignment")
            pos = m.end()
            result[m.group(1)] = value()
            ws()
            if src.startswith(";", pos):
                pos += 1
    except RecursionError:
        raise ValueError("tables nested too deeply") from None
    return result
