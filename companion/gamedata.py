"""Look-ups against data/wow.sqlite, shared by the server and the query CLI."""
from __future__ import annotations

import json
import os
import pathlib
import sqlite3

from common import DB_PATH


def connect() -> sqlite3.Connection | None:
    if not os.path.exists(DB_PATH):
        return None
    con = sqlite3.connect(pathlib.Path(os.path.abspath(DB_PATH)).as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def objectives(raw: dict) -> dict:
    obj = raw.get("objectives")
    if isinstance(obj, list):
        obj = {str(i + 1): v for i, v in enumerate(obj)}
    return obj or {}


def zone_name(con, zid) -> str:
    if zid is None:
        return "?"
    r = con.execute("select name from zones where id=?", (zid,)).fetchone()
    return r["name"] if r else f"zone {zid}"


def locate(con, table: str, eid: int) -> dict | None:
    """Name plus the centre of the zone where it spawns most often (map coordinates, 0-100)."""
    extra = ", subname, min_level, max_level" if table == "npcs" else ""
    r = con.execute(f"select name, spawns{extra} from {table} where id=?", (eid,)).fetchone()
    if not r:
        return None
    out = {"id": eid, "name": r["name"]}
    if table == "npcs":
        out["sub"] = r["subname"]
        out["lv"] = r["min_level"] if r["min_level"] == r["max_level"] else f"{r['min_level']}-{r['max_level']}"
    spawns = json.loads(r["spawns"]) if r["spawns"] else {}
    best = None
    for z, pts in spawns.items():
        pts = [p for p in pts if p and p[0] is not None and p[0] >= 0]
        if pts and (best is None or len(pts) > len(best[1])):
            best = (int(z), pts)
    if best:
        z, pts = best
        out["zone"] = zone_name(con, z)
        out["x"] = round(sum(p[0] for p in pts) / len(pts), 1)
        out["y"] = round(sum(p[1] for p in pts) / len(pts), 1)
        out["spawns"] = len(pts)
    return out


def item_sources(con, item_id: int, limit: int = 3) -> list:
    srcs = []
    for d in con.execute("select npc, max(rate) rate from item_drops where item=? "
                         "group by npc order by rate desc limit ?", (item_id, limit)):
        t = locate(con, "npcs", d["npc"])
        if t:
            t["how"] = "drop"
            t["rate"] = round(d["rate"], 1)
            srcs.append(t)
    item = con.execute("select npc_drops, object_drops, vendors from items where id=?", (item_id,)).fetchone()
    if not item:
        return srcs
    if not srcs:
        for nid in (json.loads(item["npc_drops"]) if item["npc_drops"] else [])[:limit]:
            t = locate(con, "npcs", nid)
            if t:
                t["how"] = "drop"
                srcs.append(t)
    for oid in (json.loads(item["object_drops"]) if item["object_drops"] else [])[:2]:
        t = locate(con, "objects", oid)
        if t:
            t["how"] = "object"
            srcs.append(t)
    for vid in (json.loads(item["vendors"]) if item["vendors"] else [])[:2]:
        t = locate(con, "npcs", vid)
        if t:
            t["how"] = "vendor"
            srcs.append(t)
    return srcs


def quest_rewards(con, quest_id: int) -> list:
    return [dict(x) for x in con.execute(
        "select i.id, i.name, i.item_level ilvl, i.required_level req, i.class, i.subclass "
        # json_valid: one malformed row must not break the rewards of every quest
        "from items i, json_each(case when json_valid(i.quest_rewards) then i.quest_rewards else '[]' end) j "
        "where i.quest_rewards is not null and j.value = ?",
        (quest_id,))]


def quest_details(con, quest_id: int) -> dict | None:
    r = con.execute("select * from quests where id=?", (quest_id,)).fetchone()
    if not r:
        return None
    raw = json.loads(r["raw"])
    givers = json.loads(r["starter_npcs"]) if r["starter_npcs"] else []
    enders = json.loads(r["ender_npcs"]) if r["ender_npcs"] else []
    ender_objs = json.loads(r["ender_objects"]) if r["ender_objects"] else []
    obj = objectives(raw)
    targets = []
    for o in obj.get("1") or []:
        t = o and locate(con, "npcs", o[0])
        if t:
            t["how"] = "kill"
            targets.append(t)
    for o in obj.get("2") or []:
        t = o and locate(con, "objects", o[0])
        if t:
            t["how"] = "object"
            targets.append(t)
    for o in obj.get("3") or []:
        if not o:
            continue
        item = con.execute("select name from items where id=?", (o[0],)).fetchone()
        targets.append({"how": "item", "id": o[0], "item": item["name"] if item else str(o[0]),
                        "from": item_sources(con, o[0])})
    nxt = r["next_in_chain"]
    pre = [p for p in (raw.get("preQuestSingle") or []) + (raw.get("preQuestGroup") or []) if isinstance(p, int)]
    return {
        "id": r["id"], "name": r["name"], "level": r["level"], "minLevel": r["min_level"],
        "zone": zone_name(con, r["zone"]) if r["zone"] and r["zone"] > 0 else None,
        "xp": r["xp"], "text": r["objectives_text"],
        "giver": locate(con, "npcs", givers[0]) if givers else None,
        "ender": locate(con, "npcs", enders[0]) if enders else (locate(con, "objects", ender_objs[0]) if ender_objs else None),
        "targets": targets,
        "rewards": quest_rewards(con, r["id"]),
        "prerequisites": pre,
        "next": nxt,
    }


def enrich_quest(con, q: dict) -> dict:
    d = quest_details(con, q.get("id"))
    if not d:
        return q
    for k in ("xp", "text", "minLevel", "giver", "ender", "targets", "rewards", "next"):
        q[k] = d[k]
    return q
