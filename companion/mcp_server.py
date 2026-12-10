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
import os
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamedata  # noqa: E402
from common import game_dir, read_character, saved_variables  # noqa: E402

VERSION = "0.2.0"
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


def log(msg: str) -> None:
    print(f"[wow-claude-sync mcp] {msg}", file=sys.stderr, flush=True)


class ToolError(Exception):
    """A failure the agent can act on; returned as a tool result with isError, not as a protocol error."""


# ---------------- Data: plain dicts, no protocol ----------------
def _key(s: str) -> str:
    return unicodedata.normalize("NFC", s).casefold()


def _no_data() -> str:
    gd = game_dir()
    if not os.path.isdir(gd):
        return (f"No ClaudeSync data: the game folder {gd} does not exist. Ask the user to check wow_path in "
                "config.json, or to rerun scripts\\install.ps1.")
    return ("No ClaudeSync data yet. Ask the user to log in to the game with the Claude Sync add-on enabled "
            "and type /reload.")


def load_character(name: str | None = None) -> tuple[dict, dict]:
    chars = saved_variables()
    if not chars:
        raise ToolError(_no_data())
    chosen = chars[0]
    if name:
        chosen = next((c for c in chars if _key(c["name"]) == _key(name)), None)
        if chosen is None:
            known = ", ".join(f"{c['name']} ({c['realm']})" for c in chars)
            raise ToolError(f"No ClaudeSync data for a character called {name!r}. Characters with data: {known}. "
                            f"Use one of these names, or ask the user to log in as {name} and type /reload.")
    try:
        data = read_character(chosen["path"])
    except (OSError, ValueError, IndexError) as e:
        raise ToolError(f"Could not read the saved data for {chosen['name']} ({e}). The game may be writing it: "
                        "wait a few seconds and try again. If it keeps failing, ask the user to type /reload.") from e
    if not data:
        raise ToolError(f"The saved file for {chosen['name']} holds no snapshot. Ask the user to log in as "
                        f"{chosen['name']} and type /reload.")
    return chosen, data


def _snapshot_info(c: dict, d: dict) -> dict:
    t = d.get("time")
    return {
        "date": d.get("date"),
        "reason": d.get("reason"),
        "ageSeconds": int(time.time() - t) if isinstance(t, (int, float)) else None,
    }


def _strip_icons(v):
    """Icon file IDs mean nothing to an agent; drop them to keep results small."""
    if isinstance(v, dict):
        return {k: _strip_icons(x) for k, x in v.items() if k != "icon"}
    if isinstance(v, list):
        return [_strip_icons(x) for x in v]
    return v


def character_summary(name: str | None = None) -> dict:
    c, d = load_character(name)
    p = d.get("player") or {}
    t = d.get("talents") or {}
    money = p.get("money")
    out = {
        "name": p.get("name") or c["name"], "realm": p.get("realm") or c["realm"],
        "class": p.get("class"), "race": p.get("race"), "level": p.get("level"),
        "xp": p.get("xp"), "xpMax": p.get("xpMax"), "rested": p.get("rested"),
        "money": money, "gold": round(money / 10000, 2) if isinstance(money, (int, float)) else None,
        "zone": p.get("zone"), "subzone": p.get("subzone"), "mapID": p.get("mapID"), "x": p.get("x"), "y": p.get("y"),
        "skills": [s for s in d.get("skills") or [] if s.get("cat") != "Languages"],
        "talents": {
            "tabs": [{"name": tab.get("name"), "spent": tab.get("spent"),
                      "talents": [x for x in tab.get("talents") or [] if x.get("rank")]}
                     for tab in t.get("tabs") or []],
            "unspent": t.get("unspent"),
            "loadout": t.get("loadout"),
        },
        "gear": d.get("gear") or [],
        "bags": d.get("bags") or [],
        "actions": d.get("actions") or [],
        "quests": [{"id": q.get("id"), "title": q.get("title"), "level": q.get("level"),
                    "complete": bool(q.get("complete"))} for q in d.get("quests") or []],
        "completedCount": len(d.get("completed") or []),
        **_snapshot_info(c, d),
        "errors": d.get("errors") or [],
    }
    return _strip_icons(out)


def _quest_ref(con, qid) -> dict | None:
    if not qid:
        return None
    r = con.execute("select name, level from quests where id=?", (qid,)).fetchone()
    return {"id": qid, "name": r["name"] if r else None, "level": r["level"] if r else None}


def quest_log(name: str | None = None) -> dict:
    c, d = load_character(name)
    con = gamedata.connect()
    quests = []
    try:
        for q in d.get("quests") or []:
            item = {"id": q.get("id"), "title": q.get("title"), "level": q.get("level"), "zone": q.get("zone"),
                    "complete": bool(q.get("complete")), "failed": bool(q.get("failed")),
                    "objectives": [{"text": o.get("text"), "done": bool(o.get("done"))} for o in q.get("obj") or []]}
            if con is not None:
                det = gamedata.quest_details(con, q["id"]) if isinstance(q.get("id"), int) else None
                item["inDatabase"] = det is not None
                if det:
                    item.update({k: det[k] for k in ("minLevel", "xp", "text", "giver", "ender", "targets", "rewards")})
                    item["prerequisites"] = [_quest_ref(con, p) for p in det["prerequisites"]]
                    item["next"] = _quest_ref(con, det["next"])
            quests.append(item)
    finally:
        if con is not None:
            con.close()
    p = d.get("player") or {}
    out = {"name": p.get("name") or c["name"], "realm": p.get("realm") or c["realm"], "count": len(quests),
           "quests": quests, **_snapshot_info(c, d), "databaseMissing": con is None}
    if con is None:
        out["note"] = "Quests have no givers, targets or coordinates. " + DB_MISSING
    return out


def find(con, table: str, key: str) -> list:
    """Rows by numeric ID, else exact name (any case), else names containing the text."""
    if key.isdigit():
        return con.execute(f"select * from {table} where id=?", (int(key),)).fetchall()
    rows = con.execute(f"select * from {table} where name = ? collate nocase", (key,)).fetchall()
    return rows or con.execute(f"select * from {table} where name like ? limit 15", (f"%{key}%",)).fetchall()


def quest_status(quest: str, name: str | None = None) -> dict:
    c, d = load_character(name)
    key = str(quest).strip()
    done = set(d.get("completed") or [])
    active = {q.get("id") for q in d.get("quests") or []}
    con = gamedata.connect()
    note = None
    try:
        if con is not None:
            rows = [{"id": r["id"], "name": r["name"], "level": r["level"]} for r in find(con, "quests", key)[:10]]
        elif key.isdigit():
            rows, note = [], "Quest names are unknown because the game database is missing."
        else:
            raise ToolError(DB_MISSING + " Or pass the numeric quest ID.")
    finally:
        if con is not None:
            con.close()
    if not rows and key.isdigit():
        rows = [{"id": int(key), "name": None, "level": None}]
    if not rows:
        raise ToolError(f"No quest matching {key!r} in the game database. Try a shorter part of the name, "
                        "or a numeric quest ID.")
    for r in rows:
        r["status"] = "completed" if r["id"] in done else "in_quest_log" if r["id"] in active else "not_done"
    p = d.get("player") or {}
    out = {"name": p.get("name") or c["name"], "realm": p.get("realm") or c["realm"], "query": key,
           "matches": rows, **_snapshot_info(c, d)}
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
    con = gamedata.connect()
    if con is None:
        raise ToolError(DB_MISSING)
    try:
        rows = find(con, table, key) if key else []
        if not rows:
            raise ToolError(f"Nothing found for {kind} {key!r}. Try a shorter part of the name, a numeric ID, "
                            "or another kind.")
        matches = [build(con, r) for r in rows[:limit]]
    finally:
        con.close()
    return {"kind": kind, "query": key, "matches": matches, "truncated": len(rows) > limit}


def list_characters() -> dict:
    now = time.time()
    out = []
    for c in saved_variables():
        try:
            p = read_character(c["path"]).get("player") or {}
        except (OSError, ValueError, IndexError):  # a half-written file should not break the list
            p = {}
        out.append({"name": p.get("name") or c["name"], "realm": c["realm"], "level": p.get("level"),
                    "class": p.get("class"), "race": p.get("race"), "zone": p.get("zone"),
                    "updated": int(c["mtime"]), "ageSeconds": int(now - c["mtime"])})
    result = {"characters": out}
    if not out:
        result["note"] = _no_data()
    return result


# ---------------- Tool definitions ----------------
FRESHNESS = " Data is only as fresh as the user's last /reload or logout."
COORDS = " Coordinates are map percentages (x, y from 0 to 100), as used by TomTom's /way command."
NAME_ARG = {"type": "string", "description": "Character name, any case. Omit for the character saved most recently "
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
          + COORDS + FRESHNESS, {"name": NAME_ARG}),
    _tool("get_quest_log", "Quest log with guide data",
          "Every quest in the character's quest log with objective progress and, from the local game database: "
          "quest giver, turn-in NPC or object ('ender'), kill/object/item targets with locations, drop sources "
          "with drop rates (%), rewards, prerequisites and the next quest in the chain. Use it to plan what to do "
          "next or to say where to go for a quest." + COORDS + FRESHNESS, {"name": NAME_ARG}),
    _tool("quest_status", "Has the character done a quest?",
          "Whether the character has completed a quest, has it in the quest log, or has not done it, for up to "
          "10 quests matching a name or ID. Use it for 'have I done X?' or before suggesting a quest." + FRESHNESS,
          {"quest": {"type": "string", "description": "Quest name (or part of it) or numeric quest ID, e.g. "
                                                      "'The Demon Seed' or '924'."},
           "name": NAME_ARG}, required=("quest",)),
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
          "class, race, zone and when each was last saved. Use it to find the right name for the other tools."),
]
TOOL_INDEX = {t["name"]: t for t in TOOLS}
HANDLERS = {
    "get_character": lambda a: character_summary(a.get("name")),
    "get_quest_log": lambda a: quest_log(a.get("name")),
    "quest_status": lambda a: quest_status(a["quest"], a.get("name")),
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
            data = HANDLERS[name](args)
            text = json.dumps(data, ensure_ascii=False)
            return {"content": [{"type": "text", "text": text}], "structuredContent": data, "isError": False}
        except ToolError as e:
            error = str(e)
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
        return _error(None, INVALID_REQUEST, "Expected a single JSON-RPC object (batches are not supported)")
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


def handle_line(line: bytes | str) -> dict | None:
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
    except ValueError as e:
        return _error(None, PARSE_ERROR, f"Parse error: {e}")
    return handle_message(msg)


def encode(msg: dict) -> bytes:
    try:
        text = json.dumps(msg, ensure_ascii=False, separators=(",", ":"))
        return text.encode("utf-8") + b"\n"
    except UnicodeEncodeError:  # lone surrogates from the client: fall back to \u escapes
        return json.dumps(msg, separators=(",", ":")).encode("ascii") + b"\n"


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
