"""Tests for the companion: Lua parsing, CBOR decoding and the HTTP API (with a made-up character)."""
import base64
import http.client
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
import urllib.request
from functools import partial
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "companion"))

from common import age_text, parse_lua, snapshot_age  # noqa: E402
import build_db  # noqa: E402

SAMPLE = r'''
ClaudeSyncDB = {
	["version"] = 1,
	["date"] = "2026-01-02 03:04:05",
	["player"] = {
		["name"] = "Testchar",
		["level"] = 12,
		["x"] = 52.5,
		["zone"] = "Durotar",
	},
	["quests"] = {
		{
			["id"] = 999999,
			["title"] = "A \"Quoted\" Quest",
			["level"] = 11,
			["complete"] = false,
			["obj"] = {
			},
		}, -- [1]
	},
	["completed"] = {
		1, -- [1]
		2, -- [2]
	},
	["errors"] = {
	},
}
'''


class ParseLuaTest(unittest.TestCase):
    def test_sample(self):
        db = parse_lua(SAMPLE)["ClaudeSyncDB"]
        self.assertEqual(db["player"]["name"], "Testchar")
        self.assertEqual(db["player"]["x"], 52.5)
        self.assertEqual(db["quests"][0]["title"], 'A "Quoted" Quest')
        self.assertIs(db["quests"][0]["complete"], False)
        self.assertEqual(db["completed"], [1, 2])

    def test_empty_table_is_list(self):
        db = parse_lua(SAMPLE)["ClaudeSyncDB"]
        self.assertEqual(db["quests"][0]["obj"], [])
        self.assertEqual(db["errors"], [])

    def test_sparse_integer_keys_stay_a_dict(self):
        self.assertEqual(parse_lua("x = { [1] = 'a', [5] = 'b' }")["x"], {1: "a", 5: "b"})

    def test_escapes(self):
        self.assertEqual(parse_lua(r'x = "a\nb\\c\65"')["x"], "a\nb\\cA")


class AgeTest(unittest.TestCase):
    def test_snapshot_time_wins_over_file_time(self):
        self.assertEqual(snapshot_age({"time": 1000}, 900, now=1500), 500)
        self.assertEqual(snapshot_age({"time": 1000.9}, now=1500), 499)

    def test_falls_back_to_file_time(self):
        for data in ({}, {"time": "yesterday"}, {"time": None}, {"time": float("inf")}, {"time": float("nan")},
                     [], None):
            self.assertEqual(snapshot_age(data, 900, now=1500), 600, data)

    def test_future_time_falls_back_and_never_goes_negative(self):
        self.assertEqual(snapshot_age({"time": 9000}, 900, now=1500), 600)  # clock changed after saving
        self.assertEqual(snapshot_age({"time": 9000}, now=1500), 0)
        self.assertEqual(snapshot_age({"time": 9000}, 9000, now=1500), 0)
        self.assertEqual(snapshot_age({}, 1500.4, now=1500), 0)

    def test_unknown_without_either(self):
        self.assertIsNone(snapshot_age({"time": "x"}, now=1500))
        self.assertIsNone(snapshot_age(None))

    def test_uses_the_clock(self):
        with mock.patch("time.time", return_value=2000.5):
            self.assertEqual(snapshot_age({"time": 1000}), 1000)

    def test_age_text(self):
        for seconds, text in ((None, "age unknown"), (-30, "just now"), (0, "just now"), (59, "just now"),
                              (60, "1 min ago"), (3599, "59 min ago"), (3600, "1 hour ago"), (7200, "2 hours ago"),
                              (86399, "23 hours ago"), (86400, "1 day ago"), (400000, "4 days ago")):
            self.assertEqual(age_text(seconds), text, seconds)


class CborTest(unittest.TestCase):
    def test_basic_types(self):
        # {1: "Hi", 2: [1, -2], 3: true, 4: 1.5 (half float)}
        raw = bytes([0xA4, 0x01, 0x62, 0x48, 0x69, 0x02, 0x82, 0x01, 0x21, 0x03, 0xF5, 0x04, 0xF9, 0x3E, 0x00])
        self.assertEqual(build_db.cbor(raw), {1: "Hi", 2: [1, -2], 3: True, 4: 1.5})

    def test_norm_turns_lua_arrays_into_lists(self):
        self.assertEqual(build_db.norm({1: "a", 2: {1: 5}}), ["a", [5]])
        self.assertEqual(build_db.norm({2: "a"}), {"2": "a"})

    def test_chunked_values(self):
        payload = base64.b64encode(bytes([0x83, 0x01, 0x02, 0x03])).decode()
        meta = {"X-K": "~2~", "X-K-1": payload[:3], "X-K-2": payload[3:]}
        self.assertEqual(build_db.decode(build_db.stored(meta, "X-K")), [1, 2, 3])


JPEG = bytes([0xFF, 0xD8]) + b"test"


class IconTest(unittest.TestCase):
    def setUp(self):
        import icons
        self.icons = icons
        self.tmp = tempfile.TemporaryDirectory()
        self.old = icons.MAP_PATH
        icons.MAP_PATH = os.path.join(self.tmp.name, "icons.json")
        with open(icons.MAP_PATH, "w", encoding="utf-8") as fh:
            json.dump({"132337": "ability_warrior_charge"}, fh)

    def tearDown(self):
        self.icons.MAP_PATH = self.old
        self.icons._map = None
        self.tmp.cleanup()

    def test_name_for(self):
        self.assertEqual(self.icons.name_for(132337), "ability_warrior_charge")
        self.assertEqual(self.icons.name_for(r"Interface\Icons\Spell_Fire_Fire"), "spell_fire_fire")
        self.assertIsNone(self.icons.name_for(1))
        self.assertIsNone(self.icons.name_for(None))

    def test_annotate_is_recursive(self):
        d = self.icons.annotate({"actions": [{"icon": 132337}, {"icon": 5}], "gear": []})
        self.assertEqual(d["actions"][0]["iconName"], "ability_warrior_charge")
        self.assertNotIn("iconName", d["actions"][1])

    def test_image_rejects_bad_names(self):
        self.assertIsNone(self.icons.image("../../secret"))


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        sv = os.path.join(cls.tmp.name, "_forever_", "WTF", "Account", "ACC", "Realm", "Testchar", "SavedVariables")
        os.makedirs(sv)
        with open(os.path.join(sv, "ClaudeSync.lua"), "w", encoding="utf-8") as fh:
            fh.write(SAMPLE)
        # WoW Forever layout: <realm id>\<Name>-<Realm>, saved earlier than Testchar
        sv2 = os.path.join(cls.tmp.name, "_forever_", "WTF", "Account", "ACC", "93", "Alt-Somerealm", "SavedVariables")
        os.makedirs(sv2)
        alt = os.path.join(sv2, "ClaudeSync.lua")
        with open(alt, "w", encoding="utf-8") as fh:
            fh.write(SAMPLE.replace("Testchar", "Alt"))
        os.utime(alt, (1, 1))
        cls.alt = alt
        os.environ["WCS_WOW_PATH"] = cls.tmp.name
        os.environ["WCS_FLAVOUR"] = "_forever_"  # ignore the flavour in a contributor's config.json
        import icons
        import server
        cls.cache = tempfile.TemporaryDirectory()
        icons.CACHE_DIR = cls.cache.name
        with open(os.path.join(cls.cache.name, "test_icon.jpg"), "wb") as fh:
            fh.write(JPEG)
        from http.server import ThreadingHTTPServer
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(server.Handler, directory=os.path.join(ROOT, "web")))
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        os.environ.pop("WCS_WOW_PATH", None)
        os.environ.pop("WCS_FLAVOUR", None)
        cls.tmp.cleanup()
        cls.cache.cleanup()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_health(self):
        status, body = self.get("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["characters"], 2)
        import common
        self.assertEqual(body["version"], common.addon_version())

    def test_characters(self):
        _, body = self.get("/api/characters")
        first, alt = body["characters"]
        self.assertEqual((first["name"], first["realm"], first["level"]), ("Testchar", "Realm", 12))
        self.assertEqual((alt["name"], alt["realm"]), ("Alt", "Somerealm"))

    def test_pick_forever_character_by_name(self):
        _, body = self.get("/api/character?name=alt")
        self.assertEqual(body["player"]["name"], "Alt")

    def test_character_hides_completed_unless_full(self):
        _, body = self.get("/api/character")
        self.assertTrue(body["ok"])
        self.assertNotIn("completed", body)
        self.assertEqual(body["completedCount"], 2)
        _, full = self.get("/api/character?name=testchar&full=1")
        self.assertEqual(full["completed"], [1, 2])

    def test_character_age_is_computed_per_request(self):
        import server
        _, first = self.get("/api/character")
        saved = first["fileTime"]  # this snapshot has no "time" field, so the file time counts
        self.assertIsInstance(first["ageSeconds"], int)
        for delay in (100, 5000):  # same file, so the second request is served from the cache
            with mock.patch("time.time", return_value=saved + delay + 0.5):
                _, body = self.get("/api/character")
            self.assertEqual(body["fileTime"], saved)
            self.assertEqual(body["ageSeconds"], delay)
        with mock.patch("time.time", return_value=saved + 60.5):
            _, full = self.get("/api/character?full=1")
        self.assertEqual(full["ageSeconds"], 60)
        self.assertTrue(server._cache)
        for cached in server._cache.values():
            self.assertNotIn("ageSeconds", cached)

    def test_characters_have_an_age(self):
        now = os.path.getmtime(self.alt) + 3600.5
        with mock.patch("time.time", return_value=now):
            _, body = self.get("/api/characters")
        first, alt = body["characters"]
        self.assertIsInstance(first["ageSeconds"], int)
        self.assertEqual(alt["ageSeconds"], 3600)

    def test_unknown_character_and_endpoint(self):
        _, body = self.get("/api/character?name=Nobody")
        self.assertFalse(body["ok"])
        status, _ = self.get("/api/nope")
        self.assertEqual(status, 404)

    def test_icon_route(self):
        with urllib.request.urlopen(self.base + "/icon/test_icon.jpg") as r:
            self.assertEqual(r.headers["Content-Type"], "image/jpeg")
            self.assertEqual(r.read(), JPEG)
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(self.base + "/icon/..%2F..%2Fconfig.jpg")
        cm.exception.close()
        self.assertEqual(cm.exception.code, 404)

    def test_dashboard_is_served(self):
        with urllib.request.urlopen(self.base + "/") as r:
            self.assertIn(b"Claude Sync", r.read())

    def raw(self, path, host, method="GET"):
        """Request with an exact Host header (None sends none); returns status, headers and body."""
        con = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=5)
        try:
            con.putrequest(method, path, skip_host=True)
            if host is not None:
                con.putheader("Host", host)
            con.endheaders()
            r = con.getresponse()
            return r.status, r.headers, r.read()
        finally:
            con.close()

    def test_foreign_host_is_refused(self):
        # DNS rebinding: a page on evil.example resolved to 127.0.0.1 must not read anything
        for path in ("/api/character", "/", "/icon/test_icon.jpg", "/index.html"):
            status, headers, body = self.raw(path, "evil.example:8137")
            self.assertEqual(status, 403, path)
            self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
            self.assertFalse(json.loads(body)["ok"])
            self.assertNotIn(b"Testchar", body)

    def test_missing_host_is_refused(self):
        status, _, body = self.raw("/api/character", None)
        self.assertEqual(status, 403)
        self.assertFalse(json.loads(body)["ok"])

    def send(self, request: bytes) -> bytes:
        with socket.create_connection(("127.0.0.1", self.httpd.server_address[1]), timeout=5) as s:
            s.sendall(request)
            out = b""
            while chunk := s.recv(65536):
                out += chunk
            return out

    def test_duplicate_host_is_refused(self):
        for hosts in (("localhost", "evil.example"), ("evil.example", "localhost")):
            lines = "".join(f"Host: {h}\r\n" for h in hosts)
            reply = self.send(f"GET /api/character HTTP/1.1\r\n{lines}\r\n".encode())
            self.assertTrue(reply.startswith(b"HTTP/1.0 403"), hosts)
            self.assertNotIn(b"Testchar", reply)

    def test_malformed_request_line_gets_an_error_reply(self):
        reply = self.send(b"GET / HTTP/x\r\nHost: localhost\r\n\r\n")
        self.assertIn(b"400", reply)  # it used to crash and send nothing

    def test_head_with_foreign_host_is_refused(self):
        for path in ("/", "/api/health"):
            status, _, body = self.raw(path, "evil.example", "HEAD")
            self.assertEqual(status, 403, path)
            self.assertEqual(body, b"")

    def test_lookalike_hosts_are_refused(self):
        for host in ("localhost.evil.example", "127.0.0.1.nip.io", "evil.example:80@localhost", "localhost:",
                     "localhost:80x", "[::1]x", ""):
            self.assertEqual(self.raw("/api/health", host)[0], 403, host)

    def test_local_hosts_are_allowed(self):
        port = self.httpd.server_address[1]
        for host in (f"localhost:{port}", f"127.0.0.1:{port}", "LOCALHOST", f"[::1]:{port}", "LocalHost"):
            status, _, body = self.raw("/api/character", host)
            self.assertEqual(status, 200, host)
            self.assertTrue(json.loads(body)["ok"])
        self.assertEqual(self.raw("/icon/test_icon.jpg", f"localhost:{port}")[2], JPEG)

    def test_nosniff_on_every_response(self):
        port = self.httpd.server_address[1]
        for path, host in (("/api/health", "localhost"), ("/", "localhost"), ("/icon/test_icon.jpg", "localhost"),
                           ("/icon/..%2Fx.jpg", "localhost"), ("/api/health", "evil.example")):
            _, headers, _ = self.raw(path, host.replace("localhost", f"localhost:{port}"))
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff", path)
            self.assertIsNone(headers["Access-Control-Allow-Origin"])


if __name__ == "__main__":
    unittest.main()
