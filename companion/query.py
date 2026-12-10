"""Query your character and the local game database from the command line.

  python companion/query.py me [name]            character summary (level, zone, quests, skills, talents, bars)
  python companion/query.py quests [name]        every quest in the log with givers, targets and coordinates
  python companion/query.py done <quest> [name]  has the character completed this quest? (name or ID)
  python companion/query.py quest <name|id>      quest details: giver, turn-in, targets, drop rates, rewards
  python companion/query.py npc <name|id>        NPC level, location, quests it starts/ends, notable drops
  python companion/query.py item <name|id>       who drops or sells it, which quest rewards it
  python companion/query.py object <name|id>     game object locations
  python companion/query.py sql "<query>"        read-only SQL against data/wow.sqlite

Add --json anywhere after the command to print one JSON document instead of text (the same structures as the
MCP tools; sql gives a list of rows). Errors are {"ok": false, "error": "..."} with exit code 1.

Character data comes straight from the game's SavedVariables (written on /reload or logout).
Coordinates are map percentages (x, y), as used by TomTom's /way command.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamedata  # noqa: E402
import mcp_server  # noqa: E402 - its data functions back --json
from common import age_text, read_character, saved_variables, snapshot_age  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

con = None


def db():
    global con
    if con is None:
        con = gamedata.connect()
        if con is None:
            sys.exit("Game database missing. Run: python companion/build_db.py")
    return con


def where(o) -> str:
    if not o:
        return "?"
    s = o["name"]
    if o.get("lv"):
        s += f" [L{o['lv']}]"
    if o.get("x") is not None:
        s += f" @ {o['zone']} {o['x']}, {o['y']}"
    return s


def find(table: str, key: str):
    if key.isdigit():
        return db().execute(f"select * from {table} where id=?", (int(key),)).fetchall()
    rows = db().execute(f"select * from {table} where name = ? collate nocase", (key,)).fetchall()
    return rows or db().execute(f"select * from {table} where name like ? limit 15", (f"%{key}%",)).fetchall()


def print_quest(d: dict, indent: str = "  "):
    print(f"\n== [{d['level']}] {d['name']} (id {d['id']}) min L{d['minLevel']}"
          f"{', ' + d['zone'] if d['zone'] else ''}, XP {d['xp'] or '?'}")
    if d["text"]:
        print(indent + d["text"].replace("\n", " "))
    print(f"{indent}Giver: {where(d['giver'])}")
    print(f"{indent}Turn in: {where(d['ender'])}")
    for t in d["targets"]:
        if t["how"] == "item":
            print(f"{indent}Collect: {t['item']}")
            for s in t["from"]:
                rate = f" {s['rate']}%" if s.get("rate") is not None else ""
                print(f"{indent}    {s['how']}{rate}: {where(s)}")
        else:
            print(f"{indent}{'Kill' if t['how'] == 'kill' else 'Use object'}: {where(t)}")
    for p in d["prerequisites"]:
        r = db().execute("select name from quests where id=?", (p,)).fetchone()
        print(f"{indent}Requires: {r['name'] if r else p} ({p})")
    if d["next"]:
        r = db().execute("select name from quests where id=?", (d["next"],)).fetchone()
        print(f"{indent}Next in chain: {r['name'] if r else d['next']} ({d['next']})")
    if d["rewards"]:
        print(f"{indent}Rewards: " + ", ".join(f"{r['name']} (ilvl {r['ilvl']})" for r in d["rewards"]))


def load_char(name: str | None):
    for c in saved_variables():
        if not name or c["name"].lower() == name.lower():
            return c, read_character(c["path"])
    sys.exit("No ClaudeSync data found" + (f" for {name}" if name else "") + ". Log in and type /reload.")


def cmd_me(name):
    c, d = load_char(name)
    p = d.get("player") or {}
    print(f"{p.get('name')} ({c['realm']}) level {p.get('level')} {p.get('race')} {p.get('class')}")
    print(f"Saved: {d.get('date')} ({d.get('reason')}), {age_text(snapshot_age(d, c['mtime']))}")
    if p.get("xpMax"):
        print(f"XP {p.get('xp')}/{p.get('xpMax')}, rested {p.get('rested')}")
    print(f"Gold {(p.get('money') or 0) / 10000:.2f}g · {p.get('zone')} / {p.get('subzone')} ({p.get('x')}, {p.get('y')})")
    print("\nQuest log:")
    for q in d.get("quests") or []:
        print(f"  [{q.get('level')}] {q.get('title')} (id {q.get('id')}){' COMPLETE' if q.get('complete') else ''}")
        for o in q.get("obj") or []:
            print(f"      {'[x]' if o.get('done') else '[ ]'} {o.get('text')}")
    print(f"Completed quests: {len(d.get('completed') or [])}")
    print("\nSkills: " + ", ".join(f"{s.get('name')} {s.get('rank')}/{s.get('max')}" for s in d.get("skills") or []
                                    if s.get("cat") != "Languages"))
    t = d.get("talents") or {}
    for tab in t.get("tabs") or []:
        got = [f"{x.get('name')} {x.get('rank')}/{x.get('max')}" for x in tab.get("talents") or [] if x.get("rank")]
        if got:
            print(f"Talents ({tab.get('name')}): " + ", ".join(got))
    print(f"Unspent talent points: {t.get('unspent')}")
    print("\nGear: " + ", ".join(f"{g.get('slot')}={g.get('name')}" for g in d.get("gear") or []))
    print("Bags: " + ", ".join(f"{b.get('name')} x{b.get('count')}" for b in d.get("bags") or []))
    print("Action bars: " + ", ".join(f"{a.get('slot')}[{a.get('key') or '-'}]={a.get('name')}"
                                      for a in d.get("actions") or []))
    if d.get("errors"):
        print("\nAddon errors:", d["errors"])


def cmd_quests(name):
    _, d = load_char(name)
    for q in d.get("quests") or []:
        det = gamedata.quest_details(db(), q.get("id"))
        if det:
            print_quest(det)
        else:
            print(f"\n== {q.get('title')} (id {q.get('id')}) is not in the database")
        for o in q.get("obj") or []:
            print(f"    {'[x]' if o.get('done') else '[ ]'} {o.get('text')}")


def cmd_done(args):
    key, name = args[0], (args[1] if len(args) > 1 else None)
    _, d = load_char(name)
    done = set(d.get("completed") or [])
    active = {q.get("id") for q in d.get("quests") or []}
    for r in find("quests", key)[:10]:
        state = "completed" if r["id"] in done else "in quest log" if r["id"] in active else "not done"
        print(f"[{r['level']}] {r['name']} (id {r['id']}): {state}")


COMMANDS = ("me", "quests", "done", "quest", "npc", "item", "object", "sql")


def sql_rows(query: str) -> list:
    con, problem = mcp_server.open_db()
    if con is None:
        raise mcp_server.ToolError(problem)
    try:
        return [{k: v.hex() if isinstance(v, bytes) else v for k, v in dict(r).items()} for r in con.execute(query)]
    finally:
        con.close()


def json_data(cmd: str, rest: list):
    """The --json answer for one command; raises ToolError with a message for the user."""
    arg = " ".join(rest)
    if cmd == "me":
        return mcp_server.character_summary(arg or None)
    if cmd == "quests":
        return mcp_server.quest_log(arg or None)
    if cmd not in COMMANDS:
        raise mcp_server.ToolError(f"Unknown command {cmd!r}. Pass one of: {', '.join(COMMANDS)}.")
    if not arg.strip():
        what = {"done": "quest", "sql": "query"}.get(cmd, "name or id")
        raise mcp_server.ToolError(f"Pass a {what}: python companion/query.py {cmd} <{what}>"
                                   + (" [character]" if cmd == "done" else "") + " --json")
    if cmd == "done":
        return mcp_server.quest_status(rest[0], rest[1] if len(rest) > 1 else None)
    if cmd == "sql":
        return sql_rows(arg)
    return mcp_server.lookup(cmd, arg)


def to_json(data) -> str:
    # ASCII only: a script on Windows may read stdout with the locale code page, not UTF-8.
    return json.dumps(mcp_server._finite(data), ensure_ascii=True, allow_nan=False, indent=2)


def main_json(argv: list) -> None:
    """Always prints exactly one JSON document; exit code 1 with {"ok": false, "error": ...} on any failure."""
    code = 1
    try:
        if not argv:
            raise mcp_server.ToolError(f"Pass a command: {', '.join(COMMANDS)}.")
        text, code = to_json(json_data(argv[0], argv[1:])), 0
    except mcp_server.ToolError as e:
        text = to_json({"ok": False, "error": str(e)})
    except sqlite3.Error as e:
        text = to_json({"ok": False, "error": f"Database error: {e}"})
    except Exception as e:  # noqa: BLE001 - a script reading stdout still gets one JSON document
        text = to_json({"ok": False, "error": f"{type(e).__name__}: {e}"})
    print(text)
    if code:
        sys.exit(code)


def main():
    if "--json" in sys.argv[1:]:
        main_json([a for a in sys.argv[1:] if a != "--json"])
        return
    if len(sys.argv) < 2:
        print(__doc__)
        return
    cmd, rest = sys.argv[1], sys.argv[2:]
    arg = " ".join(rest)
    if cmd == "me":
        cmd_me(arg or None)
    elif cmd == "quests":
        cmd_quests(arg or None)
    elif cmd == "done" and rest:
        cmd_done(rest)
    elif cmd == "quest":
        for r in find("quests", arg)[:8]:
            print_quest(gamedata.quest_details(db(), r["id"]))
    elif cmd == "npc":
        for r in find("npcs", arg)[:10]:
            print(f"\n{where(gamedata.locate(db(), 'npcs', r['id']))} (id {r['id']})"
                  + (f" <{r['subname']}>" if r["subname"] else ""))
            for col, label in (("quest_starts", "starts"), ("quest_ends", "ends")):
                for q in json.loads(r[col]) if r[col] else []:
                    qq = db().execute("select name, level from quests where id=?", (q,)).fetchone()
                    if qq:
                        print(f"  {label}: [{qq['level']}] {qq['name']} ({q})")
            for x in db().execute("select i.name, max(d.rate) rate from item_drops d join items i on i.id=d.item "
                                  "where d.npc=? group by d.item order by rate desc limit 8", (r["id"],)):
                print(f"  drops: {x['name']} {x['rate']:.0f}%")
    elif cmd == "item":
        for r in find("items", arg)[:8]:
            print(f"\n== {r['name']} (id {r['id']}) ilvl {r['item_level']}, requires L{r['required_level']}")
            for s in gamedata.item_sources(db(), r["id"], limit=6):
                rate = f" {s['rate']}%" if s.get("rate") is not None else ""
                print(f"  {s['how']}{rate}: {where(s)}")
            for q in json.loads(r["quest_rewards"]) if r["quest_rewards"] else []:
                qq = db().execute("select name, level from quests where id=?", (q,)).fetchone()
                print(f"  quest reward: [{qq['level'] if qq else '?'}] {qq['name'] if qq else q} ({q})")
    elif cmd == "object":
        for r in find("objects", arg)[:8]:
            print(f"{where(gamedata.locate(db(), 'objects', r['id']))} (id {r['id']})")
    elif cmd == "sql":
        for r in db().execute(arg):
            print(dict(r))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
