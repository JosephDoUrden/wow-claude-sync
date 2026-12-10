"""Local companion server for the ClaudeSync addon.

Serves the dashboard in web/ and a small JSON API, on 127.0.0.1 only:

  GET /api/health                      server, database and SavedVariables status
  GET /api/characters                  characters with ClaudeSync data, newest first
  GET /api/character[?name=&realm=]    one character (default: most recently saved), quests enriched
                                       from data/wow.sqlite; add &full=1 for completed quest IDs

Character answers carry ageSeconds: seconds since the snapshot was saved.
  GET /api/quest?id=<questID>          quest details from the game database
  GET /icon/<name>.jpg                 game icon, downloaded once from Wowhead's CDN and cached in data/

The game writes SavedVariables only on /reload, logout or exit.

Usage: python companion/server.py [--port 8137]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from common import (ROOT, WEB_DIR, addon_version, load_config, read_character,  # noqa: E402
                    saved_variables, snapshot_age)

if sys.stdout is None or sys.stderr is None:  # pythonw (Task Scheduler) has no console
    _log = open(os.path.join(ROOT, "server.log"), "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _log
    sys.stderr = sys.stderr or _log

import gamedata  # noqa: E402
import icons  # noqa: E402

VERSION = addon_version()
LOCAL_HOST = re.compile(r"(localhost|127\.0\.0\.1|\[::1\])(:\d+)?", re.IGNORECASE | re.ASCII)
_cache: dict = {}
_lock = threading.Lock()


def pick(name: str | None = None, realm: str | None = None) -> dict | None:
    for c in saved_variables():
        if (not name or c["name"].lower() == name.lower()) and (not realm or c["realm"].lower() == realm.lower()):
            return c
    return None


def character(name: str | None = None, realm: str | None = None, full: bool = False) -> dict:
    c = pick(name, realm)
    if not c:
        msg = "No ClaudeSync data yet. Log in to the game and type /reload." if not name else f"No data for {name}."
        return {"ok": False, "error": msg}
    key = (c["path"], c["mtime"], os.path.getmtime(icons.MAP_PATH) if os.path.exists(icons.MAP_PATH) else 0)
    with _lock:
        data = _cache.get(key)
        if data is None:
            data = icons.annotate(read_character(c["path"]))
            con = gamedata.connect()
            data["dbMissing"] = con is None
            if con is not None:
                try:
                    for q in data.get("quests") or []:
                        gamedata.enrich_quest(con, q)
                    for g in data.get("gear") or []:
                        r = con.execute("select item_level from items where id=?", (g.get("id"),)).fetchone()
                        g["ilvl"] = r["item_level"] if r else None
                finally:
                    con.close()
            data.update(ok=True, fileTime=c["mtime"], account=c["account"], realmFolder=c["realm"],
                        completedCount=len(data.get("completed") or []))
            _cache.clear()
            _cache[key] = data
    # The age changes every second while the file (the cache key) does not, so it is never cached.
    age = snapshot_age(data, c["mtime"])
    return {**{k: v for k, v in data.items() if full or k != "completed"}, "ageSeconds": age}


def characters() -> list:
    out = []
    for c in saved_variables():
        try:
            d = read_character(c["path"])
            p = (d.get("player") or {})
        except Exception:  # noqa: BLE001 - a half-written file should not break the list
            d, p = {}, {}
        out.append({"name": c["name"], "realm": c["realm"], "level": p.get("level"), "class": p.get("class"),
                    "race": p.get("race"), "zone": p.get("zone"), "updated": c["mtime"],
                    "ageSeconds": snapshot_age(d, c["mtime"])})
    return out


def health() -> dict:
    con = gamedata.connect()
    db = None
    if con is not None:
        db = {r["key"]: r["value"] for r in con.execute("select key, value from meta")}
        db["quests"] = con.execute("select count(*) from quests").fetchone()[0]
        con.close()
    return {"ok": True, "version": VERSION, "database": db, "characters": len(saved_variables()),
            "icons": len(icons.icon_map()), "wowPath": load_config()["wow_path"]}


class Handler(SimpleHTTPRequestHandler):
    def parse_request(self):
        # Runs before every do_* method, so no route can skip it. Refusing other host names stops
        # DNS rebinding: a web page whose domain resolves to 127.0.0.1 would otherwise read the API.
        if not super().parse_request():
            return False
        hosts = self.headers.get_all("Host") or []
        if len(hosts) == 1 and LOCAL_HOST.fullmatch(hosts[0].strip()):
            return True
        raw = json.dumps({"ok": False, "error": "Host must be localhost"}).encode("utf-8")
        self.close_connection = True
        self.send_response(403)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)
        return False

    def do_GET(self):
        url = urlparse(self.path)
        if url.path.startswith("/icon/") and url.path.endswith(".jpg"):
            body = icons.image(url.path[len("/icon/"):-len(".jpg")].lower())
            if body is None:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "public, max-age=604800")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if url.path.startswith("/api/"):
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            status = 200
            try:
                if url.path == "/api/health":
                    body = health()
                elif url.path == "/api/characters":
                    body = {"ok": True, "characters": characters()}
                elif url.path == "/api/character":
                    body = character(q.get("name"), q.get("realm"), q.get("full") == "1")
                elif url.path == "/api/quest" and q.get("id", "").isdigit():
                    con = gamedata.connect()
                    if con is None:
                        status, body = 503, {"ok": False, "error": "Game database missing: run companion/build_db.py"}
                    else:
                        try:
                            d = gamedata.quest_details(con, int(q["id"]))
                        finally:
                            con.close()
                        status, body = (200, {"ok": True, **d}) if d else (404, {"ok": False, "error": "unknown quest"})
                else:
                    status, body = 404, {"ok": False, "error": "unknown endpoint"}
            except Exception as e:  # noqa: BLE001
                status, body = 500, {"ok": False, "error": str(e)}
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        super().do_GET()

    def end_headers(self):
        path = getattr(self, "path", "")  # not set when the request line could not be parsed
        if path == "/" or path.endswith(".html"):
            self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, fmt, *args):
        if not (args and ("/api/" in str(args[0]) or "/icon/" in str(args[0]))):
            super().log_message(fmt, *args)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=load_config()["port"])
    args = ap.parse_args()
    print(f"ClaudeSync companion {VERSION}: http://localhost:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, directory=WEB_DIR)).serve_forever()


if __name__ == "__main__":
    main()
