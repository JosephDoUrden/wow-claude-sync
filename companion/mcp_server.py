"""MCP (Model Context Protocol) server over stdio, so agents can query the character through typed tools.

  python companion/mcp_server.py

The client (Claude Code, Claude Desktop, Codex...) starts this as a subprocess and exchanges JSON-RPC 2.0
messages with it, one per line. Read-only: it reads the game's SavedVariables and data/wow.sqlite.

Protocol revisions: 2026-07-28 (stateless, per-request _meta, server/discover) and, through the
initialize handshake, 2025-11-25, 2025-06-18, 2025-03-26 and 2024-11-05.
Spec: https://modelcontextprotocol.io/specification
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamedata  # noqa: E402
from common import addon_version, game_dir, read_character, saved_variables, snapshot_age  # noqa: E402

VERSION = addon_version()
MODERN_VERSIONS = ("2026-07-28",)
LEGACY_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # newest first
SUPPORTED_VERSIONS = MODERN_VERSIONS + LEGACY_VERSIONS
SERVER_INFO = {"name": "wow-claude-sync", "title": "WoW Claude Sync", "version": VERSION}
CAPABILITIES = {"tools": {"listChanged": False}}
INSTRUCTIONS = (
    "Live data about the user's World of Warcraft character and a local quest database. Use these tools "
    "instead of memory for quest, NPC and item names, locations and drop rates. Character data is only as "
    "fresh as the user's last /reload or logout: check ageSeconds and ask the user to type /reload if it is "
    "stale. Coordinates are map percentages (x, y from 0 to 100), as used by TomTom's /way command."
)

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603
UNSUPPORTED_PROTOCOL_VERSION = -32022
META_VERSION = "io.modelcontextprotocol/protocolVersion"
META_CAPABILITIES = "io.modelcontextprotocol/clientCapabilities"
META_SERVER_INFO = "io.modelcontextprotocol/serverInfo"

DB_MISSING = ("The game database is missing. Ask the user to run: python companion/build_db.py "
              "(it needs the Questie add-on installed), or to rerun scripts\\install.ps1.")
DB_DAMAGED = ("The game database is damaged or incomplete. Ask the user to rebuild it: python companion/build_db.py "
              "(it needs the Questie add-on installed), or to rerun scripts\\install.ps1.")
# What one unreadable database row can raise; that row is skipped, the rest of the answer stands.
ROW_ERRORS = (ValueError, TypeError, KeyError, IndexError, AttributeError, sqlite3.DatabaseError)
READ_ERRORS = (OSError, ValueError, IndexError, RecursionError)


def log(msg: str) -> None:
    print(f"[wow-claude-sync mcp] {msg}", file=sys.stderr, flush=True)


class ToolError(Exception):
    """A failure the agent can act on; returned as a tool result with isError, not as a protocol error."""


# ---------------- Tolerant access to snapshot values ----------------
def _key(s) -> str:
    return unicodedata.normalize("NFC", str(s)).casefold()


def _table(v) -> dict:
    return v if isinstance(v, dict) else {}


def _values(v) -> list:
    """A Lua array (or a sparse one, parsed as a dict) as a list; anything else as an empty list."""
    if isinstance(v, dict):
        return list(v.values())
    return v if isinstance(v, list) else []


def _rows(v) -> list:
    return [x for x in _values(v) if isinstance(x, dict)]


def _int(v) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and _is_id(v.strip()):
        return int(v.strip())
    return None


def _is_id(key: str) -> bool:
    return key.isascii() and key.isdigit() and len(key) < 10


def _finite(v):
    """JSON has no Infinity or NaN: a value such as 1e999 in SavedVariables becomes null."""
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, dict):
        return {k: _finite(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_finite(x) for x in v]
    return v


# ---------------- Data: plain dicts, no protocol ----------------
def _no_data() -> str:
    gd = game_dir()
    if not os.path.isdir(gd):
        return (f"No ClaudeSync data: the game folder {gd} does not exist. Ask the user to check wow_path in "
                "config.json, or to rerun scripts\\install.ps1.")
    return ("No ClaudeSync data yet. Ask the user to log in to the game with the Claude Sync add-on enabled "
            "and type /reload.")


def _who(c: dict) -> str:
    return f"{c['name']} (realm {c['realm']})"


def pick_character(name: str | None = None, realm: str | None = None) -> dict:
    """The newest character matching name (or Name-Realm) and realm; never guesses between two matches."""
    chars = saved_variables()
    if not chars:
        raise ToolError(_no_data())
    found = chars
    if name:
        found = [c for c in chars if _key(c["name"]) == _key(name)]
        if not found and "-" in name:
            n, r = name.split("-", 1)
            found = [c for c in chars if _key(c["name"]) == _key(n) and _key(c["realm"]) == _key(r)]
    if realm:
        found = [c for c in found if _key(c["realm"]) == _key(realm)]
    if not found:
        wanted = " on ".join(x for x in (f"a character named {name!r}" if name else "",
                                          f"realm {realm!r}" if realm else "") if x)
        raise ToolError(f"No ClaudeSync data for {wanted}. Characters with data: "
                        f"{', '.join(_who(c) for c in chars)}. Use one of these, or ask the user to log in to "
                        "that character and type /reload.")
    if name and len(found) > 1:
        raise ToolError(f"{len(found)} characters are called {name!r}: {', '.join(_who(c) for c in found)}. "
                        f"Call again with realm set to one of: {', '.join(c['realm'] for c in found)}.")
    return found[0]


def load_character(name: str | None = None, realm: str | None = None) -> tuple[dict, dict]:
    c = pick_character(name, realm)
    try:
        data = read_character(c["path"])
    except READ_ERRORS as e:
        raise ToolError(f"Could not read the saved data for {c['name']} ({e}). The game may be writing it: "
                        "wait a few seconds and try again. If it keeps failing, ask the user to type /reload.") from e
    if not isinstance(data, dict) or not data:
        raise ToolError(f"The saved file for {c['name']} is unreadable or holds no snapshot. Ask the user to log in "
                        f"as {c['name']} and type /reload.")
    return c, data


def _identity(c: dict, d: dict) -> dict:
    p = _table(d.get("player"))
    return {
        "name": p.get("name") if isinstance(p.get("name"), str) and p.get("name") else c["name"],
        "realm": c["realm"],
        "date": d.get("date"),
        "reason": d.get("reason"),
        "ageSeconds": snapshot_age(d),  # the snapshot's own time only; None when it has none
    }


def _strip_icons(v):
    """Icon file IDs mean nothing to an agent; drop them to keep results small."""
    if isinstance(v, dict):
        return {k: _strip_icons(x) for k, x in v.items() if k != "icon"}
    if isinstance(v, list):
        return [_strip_icons(x) for x in v]
    return v


def character_summary(name: str | None = None, realm: str | None = None) -> dict:
    c, d = load_character(name, realm)
    p = _table(d.get("player"))
    t = _table(d.get("talents"))
    money = p.get("money")
    info = _identity(c, d)
    out = {
        "name": info.pop("name"), "realm": info.pop("realm"),
        "class": p.get("class"), "race": p.get("race"), "level": p.get("level"),
        "xp": p.get("xp"), "xpMax": p.get("xpMax"), "rested": p.get("rested"),
        "money": money, "gold": round(money / 10000, 2) if isinstance(money, (int, float)) else None,
        "zone": p.get("zone"), "subzone": p.get("subzone"), "mapID": p.get("mapID"), "x": p.get("x"), "y": p.get("y"),
        "skills": [s for s in _rows(d.get("skills")) if s.get("cat") != "Languages"],
        "talents": {
            "tabs": [{"name": tab.get("name"), "spent": tab.get("spent"),
                      "talents": [x for x in _rows(tab.get("talents")) if x.get("rank")]}
                     for tab in _rows(t.get("tabs"))],
            "unspent": t.get("unspent"),
            "loadout": t.get("loadout"),
        },
        "gear": _rows(d.get("gear")),
        "bags": _rows(d.get("bags")),
        "actions": _rows(d.get("actions")),
        "quests": [{"id": q.get("id"), "title": q.get("title"), "level": q.get("level"),
                    "complete": bool(q.get("complete"))} for q in _rows(d.get("quests"))],
        "completedCount": len(_values(d.get("completed"))),
        **info,
        "errors": _values(d.get("errors")),
    }
    return _strip_icons(out)


def open_db() -> tuple[sqlite3.Connection | None, str | None]:
    """A read-only connection, or None and a message saying why it is unusable."""
    try:
        con = gamedata.connect()
    except sqlite3.DatabaseError:
        return None, DB_DAMAGED
    if con is None:
        return None, DB_MISSING
    try:
        for table in ("quests", "npcs", "objects", "items", "item_drops", "zones"):
            con.execute(f"select 1 from {table} limit 1").fetchall()
    except sqlite3.DatabaseError:
        con.close()
        return None, DB_DAMAGED
    return con, None


def _quest_ref(con, qid) -> dict | None:
    if not qid:
        return None
    r = con.execute("select name, level from quests where id=?", (qid,)).fetchone()
    return {"id": qid, "name": r["name"] if r else None, "level": r["level"] if r else None}


def _guide(con, qid: int | None) -> dict:
    """Database fields for one quest in the log; inDatabase is false when it is absent or unreadable."""
    if qid is None:
        return {"inDatabase": False}
    try:
        det = gamedata.quest_details(con, qid)
        if not det:
            return {"inDatabase": False}
        out = {"inDatabase": True}
        out.update({k: det[k] for k in ("minLevel", "xp", "text", "giver", "ender", "targets", "rewards")})
        out["prerequisites"] = [_quest_ref(con, p) for p in det["prerequisites"]]
        out["next"] = _quest_ref(con, det["next"])
        return out
    except ROW_ERRORS:
        return {"inDatabase": False, "unreadable": True}


def quest_log(name: str | None = None, realm: str | None = None) -> dict:
    c, d = load_character(name, realm)
    con, problem = open_db()
    quests = []
    try:
        for q in _rows(d.get("quests")):
            qid = _int(q.get("id"))
            item = {"id": qid if qid is not None else q.get("id"), "title": q.get("title"), "level": q.get("level"),
                    "zone": q.get("zone"), "complete": bool(q.get("complete")), "failed": bool(q.get("failed")),
                    "objectives": [{"text": o.get("text"), "done": bool(o.get("done"))} for o in _rows(q.get("obj"))]}
            if con is not None:
                item.update(_guide(con, qid))
            quests.append(item)
    finally:
        if con is not None:
            con.close()
    out = {**_identity(c, d), "count": len(quests), "quests": quests, "databaseMissing": con is None}
    if problem:
        out["note"] = "Quests have no givers, targets or coordinates. " + problem
    return out


def find(con, table: str, key: str) -> list:
    """Rows by numeric ID, else exact name (any case), else names containing the text."""
    if _is_id(key):
        return con.execute(f"select * from {table} where id=?", (int(key),)).fetchall()
    rows = con.execute(f"select * from {table} where name = ? collate nocase", (key,)).fetchall()
    return rows or con.execute(f"select * from {table} where name like ? limit 15", (f"%{key}%",)).fetchall()


def quest_status(quest: str, name: str | None = None, realm: str | None = None) -> dict:
    key = str(quest).strip()
    if not key:
        raise ToolError("Pass a quest name (or part of it) or a numeric quest ID in 'quest'.")
    c, d = load_character(name, realm)
    done = {_int(x) for x in _values(d.get("completed"))}
    active = {_int(q.get("id")) for q in _rows(d.get("quests"))}
    con, problem = open_db()
    rows, note = None, None
    if con is not None:
        try:
            rows = [{"id": r["id"], "name": r["name"], "level": r["level"]} for r in find(con, "quests", key)[:10]]
        except sqlite3.DatabaseError:
            problem = DB_DAMAGED
        finally:
            con.close()
    if rows is None:
        if not _is_id(key):
            raise ToolError(problem + " Or pass the numeric quest ID.")
        rows, note = [], "Quest names are unknown. " + problem
    if not rows and _is_id(key):
        rows = [{"id": int(key), "name": None, "level": None}]
    if not rows:
        raise ToolError(f"No quest matching {key!r} in the game database. Try a shorter part of the name, "
                        "or a numeric quest ID.")
    for r in rows:
        r["status"] = "completed" if r["id"] in done else "in_quest_log" if r["id"] in active else "not_done"
    out = {**_identity(c, d), "query": key, "matches": rows}
    if note:
        out["note"] = note
    return out


def _npc(con, r) -> dict:
    n = gamedata.locate(con, "npcs", r["id"])
    for col, label in (("quest_starts", "starts"), ("quest_ends", "ends")):
        n[label] = [ref for ref in (_quest_ref(con, q) for q in (json.loads(r[col]) if r[col] else []))
                    if ref and ref["name"]]
    n["drops"] = [{"id": x["id"], "name": x["name"], "rate": round(x["rate"], 1)} for x in con.execute(
        "select i.id, i.name, max(d.rate) rate from item_drops d join items i on i.id=d.item "
        "where d.npc=? group by d.item order by rate desc limit 8", (r["id"],))]
    return n


def _item(con, r) -> dict:
    return {"id": r["id"], "name": r["name"], "itemLevel": r["item_level"], "requiredLevel": r["required_level"],
            "sources": gamedata.item_sources(con, r["id"], limit=6),
            "rewardFrom": [_quest_ref(con, q) for q in (json.loads(r["quest_rewards"]) if r["quest_rewards"] else [])]}


def _quest(con, r) -> dict:
    q = gamedata.quest_details(con, r["id"])
    q["prerequisites"] = [_quest_ref(con, p) for p in q["prerequisites"]]
    q["next"] = _quest_ref(con, q["next"])
    return q


LOOKUPS = {
    "quest": ("quests", 8, _quest),
    "npc": ("npcs", 10, _npc),
    "item": ("items", 8, _item),
    "object": ("objects", 8, lambda con, r: gamedata.locate(con, "objects", r["id"])),
}


def lookup(kind: str, query: str) -> dict:
    table, limit, build = LOOKUPS[kind]
    key = str(query).strip()
    con, problem = open_db()
    if con is None:
        raise ToolError(problem)
    try:
        try:
            rows = find(con, table, key) if key else []
        except sqlite3.DatabaseError as e:
            raise ToolError(DB_DAMAGED) from e
        if not rows:
            raise ToolError(f"Nothing found for {kind} {key!r}. Try a shorter part of the name, a numeric ID, "
                            "or another kind.")
        matches, skipped = [], 0
        for r in rows[:limit]:
            try:
                matches.append(build(con, r))
            except ROW_ERRORS:
                skipped += 1
    finally:
        con.close()
    if not matches:
        raise ToolError(f"Found {skipped} {kind} entries for {key!r}, but none could be read. " + DB_DAMAGED)
    out = {"kind": kind, "query": key, "matches": matches, "truncated": len(rows) > limit}
    if skipped:
        out["unreadable"] = skipped
    return out


def list_characters() -> dict:
    now = time.time()
    out = []
    for c in saved_variables():
        try:
            p = _table(_table(read_character(c["path"])).get("player"))
        except READ_ERRORS:  # a half-written or malformed file should not break the list
            p = {}
        out.append({"name": p.get("name") if isinstance(p.get("name"), str) and p.get("name") else c["name"],
                    "realm": c["realm"], "level": p.get("level"), "class": p.get("class"), "race": p.get("race"),
                    "zone": p.get("zone"), "updated": int(c["mtime"]),
                    "ageSeconds": snapshot_age(None, c["mtime"], now)})
    result = {"characters": out}
    if not out:
        result["note"] = _no_data()
    return result


# ---------------- Tool definitions ----------------
FRESHNESS = " Data is only as fresh as the user's last /reload or logout."
COORDS = " Coordinates are map percentages (x, y from 0 to 100), as used by TomTom's /way command."
NAME_ARG = {"type": "string", "description": "Character name, any case, or Name-Realm. Omit for the character "
                                             "saved most recently (see list_characters)."}
REALM_ARG = {"type": "string", "description": "Realm, any case. Needed only when two characters share a name "
                                              "(see list_characters)."}
READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


def _tool(name, title, description, properties=None, required=()):
    schema = {"type": "object", "properties": properties or {}, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {"name": name, "title": title, "description": description, "inputSchema": schema,
            "annotations": dict(READ_ONLY, title=title)}


TOOLS = [
    _tool("get_character", "Character summary",
          "Summary of the player's character: name, realm, class, race, level, XP, gold, current zone and "
          "position, skills, talents, equipped gear, bag items, action bars with key bindings, and the quest log "
          "titles. Includes the snapshot's date, reason and ageSeconds, completedCount (number of completed "
          "quests, not the list) and any add-on errors. Use it first to answer questions about the character."
          + COORDS + FRESHNESS, {"name": NAME_ARG, "realm": REALM_ARG}),
    _tool("get_quest_log", "Quest log with guide data",
          "Every quest in the character's quest log with objective progress and, from the local game database: "
          "quest giver, turn-in NPC or object ('ender'), kill/object/item targets with locations, drop sources "
          "with drop rates (%), rewards, prerequisites and the next quest in the chain. Use it to plan what to do "
          "next or to say where to go for a quest." + COORDS + FRESHNESS, {"name": NAME_ARG, "realm": REALM_ARG}),
    _tool("quest_status", "Has the character done a quest?",
          "Whether the character has completed a quest, has it in the quest log, or has not done it, for up to "
          "10 quests matching a name or ID. Use it for 'have I done X?' or before suggesting a quest." + FRESHNESS,
          {"quest": {"type": "string", "description": "Quest name (or part of it) or numeric quest ID, e.g. "
                                                      "'The Demon Seed' or '924'."},
           "name": NAME_ARG, "realm": REALM_ARG}, required=("quest",)),
    _tool("lookup", "Look up a quest, NPC, item or object",
          "Search the local game database (built from QuestieDB) by name or ID. quest: giver, turn-in, targets, "
          "drop rates, rewards, chain. npc: level, location, quests it starts and ends, notable drops. item: who "
          "drops or sells it and which quests reward it. object: locations. Does not depend on the character."
          + COORDS + " Positions come from QuestieDB without its corrections, so a rare one may be off.",
          {"kind": {"type": "string", "enum": list(LOOKUPS), "description": "What to look up."},
           "query": {"type": "string", "description": "Name (exact or part of it) or numeric ID."}},
          required=("kind", "query")),
    _tool("list_characters", "Characters with data",
          "Characters that have ClaudeSync data on this computer, most recently saved first, with realm, level, "
          "class, race, zone and when each was last saved. Use it to find the right name for the other tools; "
          "when two characters share a name, pass the realm as well."),
]
TOOL_INDEX = {t["name"]: t for t in TOOLS}
HANDLERS = {
    "get_character": lambda a: character_summary(a.get("name"), a.get("realm")),
    "get_quest_log": lambda a: quest_log(a.get("name"), a.get("realm")),
    "quest_status": lambda a: quest_status(a["quest"], a.get("name"), a.get("realm")),
    "lookup": lambda a: lookup(a["kind"], a["query"]),
    "list_characters": lambda a: list_characters(),
}


def validate(schema: dict, args: dict) -> str | None:
    """Checks the flat schemas above. Returns a message for the agent, or None."""
    props = schema.get("properties", {})
    unknown = [k for k in args if k not in props]
    if unknown:
        return f"Unknown argument(s): {', '.join(unknown)}. Allowed: {', '.join(props) or 'none'}."
    for k in schema.get("required", []):
        if args.get(k) in (None, ""):
            return f"Missing required argument '{k}'."
    for k, v in args.items():
        spec = props[k]
        if v is None:
            continue
        if spec.get("type") == "string" and not isinstance(v, str):
            if isinstance(v, int) and not isinstance(v, bool):
                args[k] = str(v)  # be forgiving with numeric IDs
            else:
                return f"Argument '{k}' must be a string."
        if "enum" in spec and args[k] not in spec["enum"]:
            return f"Argument '{k}' must be one of: {', '.join(spec['enum'])}."
    return None


def call_tool(name: str, args: dict) -> dict:
    error = validate(TOOL_INDEX[name]["inputSchema"], args)
    if error is None:
        try:
            data = _finite(HANDLERS[name](args))
            text = json.dumps(data, ensure_ascii=False, allow_nan=False)
            return {"content": [{"type": "text", "text": text}], "structuredContent": data, "isError": False}
        except ToolError as e:
            error = str(e)
        except sqlite3.DatabaseError as e:
            log(f"{name} failed: {e!r}")
            error = DB_DAMAGED
        except Exception as e:  # noqa: BLE001 - report it to the agent, keep serving
            log(f"{name} failed: {e!r}")
            error = f"{name} failed unexpectedly: {e}. Try again; if it persists, ask the user to check server logs."
    return {"content": [{"type": "text", "text": error}], "isError": True}


# ---------------- JSON-RPC dispatch ----------------
class RpcError(Exception):
    def __init__(self, code: int, message: str, data=None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def _initialize(params: dict) -> dict:
    requested = params.get("protocolVersion")
    if not isinstance(requested, str):
        raise RpcError(INVALID_PARAMS, "initialize needs a protocolVersion string")
    version = requested if requested in LEGACY_VERSIONS else LEGACY_VERSIONS[0]
    return {"protocolVersion": version, "capabilities": CAPABILITIES, "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS}


def _discover(params: dict) -> dict:
    return {"supportedVersions": list(SUPPORTED_VERSIONS), "capabilities": CAPABILITIES,
            "_meta": {META_SERVER_INFO: SERVER_INFO}, "instructions": INSTRUCTIONS,
            "ttlMs": 3_600_000, "cacheScope": "public"}


def _tools_list(params: dict) -> dict:
    return {"tools": TOOLS, "ttlMs": 3_600_000, "cacheScope": "public"}


def _tools_call(params: dict) -> dict:
    name = params.get("name")
    if not isinstance(name, str):
        raise RpcError(INVALID_PARAMS, "tools/call needs a tool name")
    if name not in TOOL_INDEX:
        raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}. Available: {', '.join(TOOL_INDEX)}")
    args = params.get("arguments")
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise RpcError(INVALID_PARAMS, "tools/call arguments must be an object")
    return call_tool(name, dict(args))


METHODS = {
    "initialize": _initialize,
    "ping": lambda params: {},
    "server/discover": _discover,
    "tools/list": _tools_list,
    "tools/call": _tools_call,
}


def _error(rid, code: int, message: str, data=None) -> dict:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": rid, "error": err}


def handle_message(msg) -> dict | None:
    """One parsed JSON-RPC message in, one response (or None for notifications and stray responses) out."""
    if not isinstance(msg, dict):
        return _error(None, INVALID_REQUEST, "Expected a JSON-RPC request object")
    rid = msg.get("id")
    has_id = "id" in msg and (isinstance(rid, str) or (isinstance(rid, int) and not isinstance(rid, bool)))
    method = msg.get("method")
    if method is None and ("result" in msg or "error" in msg):
        return None  # a response from the client; this server never sends requests
    if msg.get("jsonrpc") != "2.0" or not isinstance(method, str) or ("id" in msg and not has_id):
        return _error(rid if has_id else None, INVALID_REQUEST, "Invalid JSON-RPC 2.0 request")
    if not has_id:
        return None  # notification: notifications/initialized, cancelled and anything else need no answer
    params = msg.get("params", {})
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _error(rid, INVALID_PARAMS, "params must be an object")
    meta = params.get("_meta")
    modern = isinstance(meta, dict) and META_VERSION in meta
    try:
        if modern:
            version = meta[META_VERSION]
            if version not in SUPPORTED_VERSIONS:
                raise RpcError(UNSUPPORTED_PROTOCOL_VERSION, "Unsupported protocol version",
                               {"supported": list(SUPPORTED_VERSIONS), "requested": version})
            if not isinstance(meta.get(META_CAPABILITIES), dict):
                raise RpcError(INVALID_PARAMS, f"_meta must include {META_CAPABILITIES}")
        handler = METHODS.get(method)
        if handler is None:
            raise RpcError(METHOD_NOT_FOUND, f"Method not found: {method}")
        result = {"resultType": "complete", **handler(params)}
        if modern:
            result["_meta"] = {**result.get("_meta", {}), META_SERVER_INFO: SERVER_INFO}
        return {"jsonrpc": "2.0", "id": rid, "result": result}
    except RpcError as e:
        return _error(rid, e.code, e.message, e.data)
    except Exception as e:  # noqa: BLE001 - one bad request must never stop the server
        log(f"{method} failed: {e!r}")
        return _error(rid, INTERNAL_ERROR, f"Internal error: {e}")


def handle_line(line: bytes | str) -> dict | list | None:
    """One line in; a response, a list of responses for a batch (2025-03-26), or None when nothing is owed."""
    if isinstance(line, bytes):
        try:
            line = line.decode("utf-8")
        except UnicodeDecodeError:
            return _error(None, PARSE_ERROR, "Parse error: input is not UTF-8")
    line = line.strip().lstrip("﻿")
    if not line:
        return None
    try:
        msg = json.loads(line)
    except (ValueError, RecursionError) as e:
        return _error(None, PARSE_ERROR, f"Parse error: {type(e).__name__}")
    if isinstance(msg, list):
        if not msg:
            return _error(None, INVALID_REQUEST, "Empty batch")
        responses = [r for r in (handle_message(m) for m in msg) if r is not None]
        return responses or None
    return handle_message(msg)


def encode(msg) -> bytes:
    msg = _finite(msg)
    try:
        text = json.dumps(msg, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return text.encode("utf-8") + b"\n"
    except UnicodeEncodeError:  # lone surrogates from the client: fall back to \u escapes
        return json.dumps(msg, allow_nan=False, separators=(",", ":")).encode("ascii") + b"\n"


def serve(stdin, stdout) -> None:
    """Read messages from a binary stream until EOF, writing each response as one line of UTF-8 JSON."""
    while True:
        line = stdin.readline()
        if not line:
            return
        response = handle_line(line)
        if response is not None:
            stdout.write(encode(response))
            stdout.flush()


def main() -> None:
    if sys.stdin is None or sys.stdout is None:
        sys.exit("mcp_server.py must be started by an MCP client with stdin and stdout attached.")
    if sys.platform == "win32":  # never let the C runtime translate \n into \r\n on the protocol stream
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr  # a stray print() must never reach the protocol stream
    log(f"{VERSION} ready on stdio (protocol {', '.join(SUPPORTED_VERSIONS)})")
    try:
        serve(stdin, stdout)
    except (BrokenPipeError, KeyboardInterrupt):
        pass


if __name__ == "__main__":
    main()
