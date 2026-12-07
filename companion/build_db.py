"""Build a local SQLite game database from the data baked into the QuestieDB addon.

Source: <game>\\Interface\\AddOns\\QuestieDB\\QuestieDB_<Flavour>.toc (base64-encoded CBOR lines)
Output: data\\wow.sqlite (zones, quests, npcs, objects, items, item_drops)

QuestieDB is GPL-3.0 and is not redistributed here: the data is read from your own
installed copy and stays on your machine. QuestieDB "corrections" files are not applied.

Usage: python companion/build_db.py [--toc PATH]
"""
from __future__ import annotations

import argparse
import base64
import glob
import json
import os
import re
import sqlite3
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA_DIR, DB_PATH, addons_dir  # noqa: E402


# ---------------- CBOR (the subset QuestieDB uses) ----------------
def cbor(data: bytes):
    pos = 0

    def item():
        nonlocal pos
        b = data[pos]
        pos += 1
        major, info = b >> 5, b & 31
        if major == 7:
            if info == 20: return False
            if info == 21: return True
            if info in (22, 23): return None
            if info == 25:
                v = struct.unpack(">e", data[pos:pos + 2])[0]; pos += 2; return v
            if info == 26:
                v = struct.unpack(">f", data[pos:pos + 4])[0]; pos += 4; return v
            if info == 27:
                v = struct.unpack(">d", data[pos:pos + 8])[0]; pos += 8; return v
            raise ValueError(f"unsupported CBOR simple value {info}")
        if info < 24:
            n = info
        elif info == 24:
            n = data[pos]; pos += 1
        elif info == 25:
            n = struct.unpack(">H", data[pos:pos + 2])[0]; pos += 2
        elif info == 26:
            n = struct.unpack(">I", data[pos:pos + 4])[0]; pos += 4
        elif info == 27:
            n = struct.unpack(">Q", data[pos:pos + 8])[0]; pos += 8
        else:
            raise ValueError("indefinite-length CBOR is not supported")
        if major == 0: return n
        if major == 1: return -1 - n
        if major in (2, 3):
            v = data[pos:pos + n]; pos += n
            return v.decode("utf-8", "replace")
        if major == 4: return [item() for _ in range(n)]
        if major == 5:
            d = {}
            for _ in range(n):
                k = item()
                d[k] = item()
            return d
        if major == 6: return item()  # tag: ignore
        raise ValueError(f"unknown CBOR major type {major}")

    return item()


def norm(v):
    """Turn Lua-style {1: .., 2: ..} maps into lists so they serialise cleanly to JSON."""
    if isinstance(v, dict):
        keys = list(v.keys())
        if keys and all(isinstance(k, int) for k in keys) and sorted(keys) == list(range(1, len(keys) + 1)):
            return [norm(v[k]) for k in sorted(keys)]
        return {str(k): norm(x) for k, x in v.items()}
    if isinstance(v, list):
        return [norm(x) for x in v]
    return v


# ---------------- TOC metadata ----------------
def load_meta(toc: str) -> dict:
    meta = {}
    with open(toc, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("## X-"):
                k, _, v = line[3:].partition(":")
                meta[k.strip()] = v.strip()
    return meta


def stored(meta: dict, key: str):
    v = meta.get(key)
    if v is None:
        return None
    m = re.fullmatch(r"~(\d+)~", v)  # long values are split into numbered chunks
    if m:
        return "".join(meta[f"{key}-{i}"] for i in range(1, int(m.group(1)) + 1))
    return v


def decode(b64: str, compressed: bool = False):
    raw = base64.b64decode(b64)
    if compressed:
        for wbits in (15, -15, 31):
            try:
                raw = zlib.decompress(raw, wbits)
                break
            except zlib.error:
                continue
    return cbor(raw)


def schema(qdb: str, name: str):
    src = open(os.path.join(qdb, "src", "meta", f"{name}Meta.lua"), encoding="utf-8").read()
    names = {int(a): b for a, b in re.findall(r"\[(\d+)\]='(\w+)'", src.split("names = {")[1].split("}")[0])}
    types = {int(a): b for a, b in re.findall(r"\[(\d+)\]='(\w+)'", src.split("types = {")[1].split("}")[0])}
    return names, types


def entities(meta: dict, qdb: str, prefix: str, schema_name: str):
    names, types = schema(qdb, schema_name)
    ids = norm(decode(stored(meta, f"X-{prefix}-IDS"), compressed=True))
    for eid in ids:
        s = stored(meta, f"X-{prefix}-{eid}-S")
        row = decode(s) if s else {}
        rec = {"id": eid}
        mask = row.get("p", 0) if isinstance(row, dict) else 0  # presence mask for table fields
        for idx, fname in names.items():
            if types[idx] == "table":
                if (mask >> (idx - 1)) & 1:
                    v = stored(meta, f"X-{prefix}-{eid}-{idx}")
                    if v:
                        rec[fname] = norm(decode(v))
            elif isinstance(row, dict) and idx in row:
                rec[fname] = row[idx]
        yield rec


# ---------------- Optional helper tables shipped with QuestieDB ----------------
def read_optional(path: str):
    return open(path, encoding="utf-8").read() if os.path.exists(path) else None


def zone_names(qdb: str) -> dict:
    src = read_optional(os.path.join(qdb, "src", "corrections", "enum", "zones.lua"))
    if not src or "constants.zoneIDs = {" not in src:
        return {}
    block = src.split("constants.zoneIDs = {")[1].split("\n}")[0]
    out = {}
    for sym, zid in re.findall(r"^\s*([A-Z0-9_]+)\s*=\s*(-?\d+)", block, re.M):
        out.setdefault(int(zid), sym.replace("_", " ").title())
    return out


def support_dir(qdb: str, toc: str) -> str:
    """support/<Flavour> for QuestieDB_<Flavour>.toc, falling back to any support folder."""
    flavour = os.path.basename(toc)[len("QuestieDB_"):-len(".toc")]
    path = os.path.join(qdb, "support", flavour)
    return path if os.path.isdir(path) else os.path.join(qdb, "support", "*")


def quest_xp(sup: str) -> dict:
    out = {}
    # sorted: xpDB-classic.lua wins over later files such as xpDB-traces.lua
    for path in sorted(glob.glob(os.path.join(sup, "QuestXP", "xpDB-*.lua"))):
        src = open(path, encoding="utf-8").read()
        for q, _lvl, xp in re.findall(r"\[(\d+)\]\s*=\s*\{(-?\d+),\s*(\d+)\}", src):
            out.setdefault(int(q), int(xp))
    return out


def item_drops(sup: str) -> list:
    out = []
    for path in sorted(glob.glob(os.path.join(sup, "DropTables", "*ItemDrops.lua"))):
        src = open(path, encoding="utf-8").read()
        for item_id, body in re.findall(r"\[(\d+)\]\s*=\s*\{[^\n]*\n(.*?)\n\s*\},", src, re.S):
            for npc, rate in re.findall(r"\[(\d+)\]\s*=\s*([\d.]+)", body):
                out.append((int(item_id), int(npc), float(rate)))
    return out


SCHEMA = """
CREATE TABLE zones(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE quests(id INTEGER PRIMARY KEY, name TEXT, level INT, min_level INT, max_level INT, races INT,
  classes INT, zone INT, objectives_text TEXT, starter_npcs TEXT, starter_objects TEXT, starter_items TEXT,
  ender_npcs TEXT, ender_objects TEXT, pre_group TEXT, pre_single TEXT, next_in_chain INT, breadcrumb_for INT,
  xp INT, raw TEXT);
CREATE TABLE npcs(id INTEGER PRIMARY KEY, name TEXT, subname TEXT, min_level INT, max_level INT, rank INT,
  zone INT, friendly_to TEXT, npc_flags INT, quest_starts TEXT, quest_ends TEXT, spawns TEXT, raw TEXT);
CREATE TABLE objects(id INTEGER PRIMARY KEY, name TEXT, zone INT, quest_starts TEXT, quest_ends TEXT, spawns TEXT, raw TEXT);
CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT, item_level INT, required_level INT, class INT, subclass INT,
  npc_drops TEXT, object_drops TEXT, vendors TEXT, start_quest INT, quest_rewards TEXT, related_quests TEXT, raw TEXT);
CREATE TABLE item_drops(item INT, npc INT, rate REAL);
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
"""


def find_toc() -> str | None:
    tocs = sorted(glob.glob(os.path.join(addons_dir(), "QuestieDB", "QuestieDB_*.toc")))
    return tocs[0] if tocs else None


def build(toc: str, out: str = DB_PATH) -> None:
    qdb = os.path.dirname(toc)
    meta = load_meta(toc)
    if "X-Quest-IDS" not in meta:
        sys.exit(f"{toc} has no baked database lines (## X-Quest-IDS). Is this the right QuestieDB file?")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    c = con.cursor()
    c.executescript(SCHEMA)
    c.executemany("INSERT INTO zones VALUES(?,?)", zone_names(qdb).items())
    j = lambda v: json.dumps(v, ensure_ascii=False) if v is not None else None  # noqa: E731
    g = lambda arr, i: arr[i] if isinstance(arr, list) and len(arr) > i else None  # noqa: E731

    sup = support_dir(qdb, toc)
    xp = quest_xp(sup)
    n = 0
    for q in entities(meta, qdb, "Quest", "quest"):
        sb, fb = q.get("startedBy") or [], q.get("finishedBy") or []
        c.execute("INSERT INTO quests VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            q["id"], q.get("name"), q.get("questLevel"), q.get("requiredLevel"), q.get("requiredMaxLevel"),
            q.get("requiredRaces"), q.get("requiredClasses"), q.get("zoneOrSort"),
            "\n".join(x for x in (q.get("objectivesText") or []) if isinstance(x, str)),
            j(g(sb, 0)), j(g(sb, 1)), j(g(sb, 2)), j(g(fb, 0)), j(g(fb, 1)),
            j(q.get("preQuestGroup")), j(q.get("preQuestSingle")), q.get("nextQuestInChain"),
            q.get("breadcrumbForQuestId"), xp.get(q["id"]), j(q)))
        n += 1
    print("quests:", n)

    n = 0
    for e in entities(meta, qdb, "Npc", "npc"):
        c.execute("INSERT INTO npcs VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            e["id"], e.get("name"), e.get("subName"), e.get("minLevel"), e.get("maxLevel"), e.get("rank"),
            e.get("zoneID"), e.get("friendlyToFaction"), e.get("npcFlags"),
            j(e.get("questStarts")), j(e.get("questEnds")), j(e.get("spawns")), j(e)))
        n += 1
    print("npcs:", n)

    n = 0
    for e in entities(meta, qdb, "Object", "object"):
        c.execute("INSERT INTO objects VALUES(?,?,?,?,?,?,?)", (
            e["id"], e.get("name"), e.get("zoneID"), j(e.get("questStarts")), j(e.get("questEnds")),
            j(e.get("spawns")), j(e)))
        n += 1
    print("objects:", n)

    n = 0
    for e in entities(meta, qdb, "Item", "item"):
        c.execute("INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            e["id"], e.get("name"), e.get("itemLevel"), e.get("requiredLevel"), e.get("class"), e.get("subClass"),
            j(e.get("npcDrops")), j(e.get("objectDrops")), j(e.get("vendors")), e.get("startQuest"),
            j(e.get("questRewards")), j(e.get("relatedQuests")), j(e)))
        n += 1
    print("items:", n)

    drops = item_drops(sup)
    c.executemany("INSERT INTO item_drops VALUES(?,?,?)", drops)
    print("drop rates:", len(drops))
    c.executemany("INSERT INTO meta VALUES(?,?)", [("source", os.path.basename(toc)),
                                                  ("source_mtime", str(int(os.path.getmtime(toc))))])
    c.executescript("""
    CREATE INDEX q_name ON quests(name); CREATE INDEX n_name ON npcs(name);
    CREATE INDEX i_name ON items(name); CREATE INDEX o_name ON objects(name);
    CREATE INDEX d_item ON item_drops(item); CREATE INDEX d_npc ON item_drops(npc);
    """)
    con.commit()
    con.close()
    os.replace(tmp, out)
    print(f"written: {out} ({os.path.getsize(out) // 1024} KB)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--toc", help="path to QuestieDB_<Flavour>.toc (default: found via config.json)")
    args = ap.parse_args()
    toc = args.toc or find_toc()
    if not toc or not os.path.exists(toc):
        sys.exit("QuestieDB was not found. Install the Questie addon (it ships QuestieDB), "
                 "or pass --toc <path to QuestieDB_*.toc>.")
    os.makedirs(DATA_DIR, exist_ok=True)
    build(toc)


if __name__ == "__main__":
    main()
