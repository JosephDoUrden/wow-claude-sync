"""Tests for the MCP server (companion/mcp_server.py), with made-up characters and a tiny game database."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER = os.path.join(ROOT, "companion", "mcp_server.py")
sys.path.insert(0, os.path.join(ROOT, "companion"))

import build_db  # noqa: E402
import gamedata  # noqa: E402
import mcp_server  # noqa: E402

CHARACTER = r'''
ClaudeSyncDB = {
	["version"] = 1,
	["reason"] = "reload",
	["time"] = 1700000000,
	["date"] = "2026-01-02 03:04:05",
	["player"] = {
		["name"] = "Testchar",
		["realm"] = "Testrealm",
		["race"] = "Orc",
		["class"] = "Warrior",
		["level"] = 12,
		["xp"] = 500,
		["xpMax"] = 7000,
		["rested"] = 0,
		["money"] = 123456,
		["zone"] = "Durotar",
		["subzone"] = "Razor Hill",
		["x"] = 52.5,
		["y"] = 43.1,
	},
	["quests"] = {
		{
			["id"] = 9001,
			["title"] = "The Test Quest",
			["level"] = 5,
			["zone"] = "Durotar",
			["complete"] = false,
			["obj"] = {
				{
					["text"] = "Test Boar slain: 3/8",
					["type"] = "monster",
					["done"] = false,
				}, -- [1]
			},
		}, -- [1]
		{
			["id"] = 424242,
			["title"] = "A Quest Nobody Knows",
			["level"] = 10,
			["obj"] = {
			},
		}, -- [2]
	},
	["completed"] = {
		1, -- [1]
		2, -- [2]
		9002, -- [3]
	},
	["skills"] = {
		{ ["name"] = "Swords", ["cat"] = "Weapon Skills", ["rank"] = 40, ["max"] = 60, },
		{ ["name"] = "Orcish", ["cat"] = "Languages", ["rank"] = 300, ["max"] = 300, },
	},
	["talents"] = {
		["tabs"] = {
			{
				["name"] = "Arms",
				["spent"] = 1,
				["talents"] = {
					{ ["name"] = "Improved Heroic Strike", ["rank"] = 1, ["max"] = 3, ["icon"] = 132282, },
					{ ["name"] = "Deflection", ["rank"] = 0, ["max"] = 5, },
				},
			},
		},
		["unspent"] = 2,
	},
	["gear"] = {
		{ ["slot"] = "MainHand", ["name"] = "Test Sword", ["id"] = 301, ["icon"] = 135274, },
	},
	["bags"] = {
		{ ["name"] = "Linen Cloth", ["id"] = 2589, ["count"] = 7, },
	},
	["actions"] = {
		{ ["slot"] = 1, ["type"] = "spell", ["id"] = 78, ["name"] = "Heroic Strike", ["key"] = "1", ["icon"] = 132282, },
	},
	["spells"] = {
		{ ["tab"] = "Arms", ["name"] = "Heroic Strike", },
	},
	["errors"] = {
	},
}
'''

ALT_NAME = "Zoë"  # non-ASCII on purpose


def write_wow_tree(base: str) -> None:
    """Two made-up characters: Testchar (classic layout, newest) and Zoë (WoW Forever layout, older)."""
    sv = os.path.join(base, "_forever_", "WTF", "Account", "ACC", "Testrealm", "Testchar", "SavedVariables")
    os.makedirs(sv)
    with open(os.path.join(sv, "ClaudeSync.lua"), "w", encoding="utf-8") as fh:
        fh.write(CHARACTER)
    sv2 = os.path.join(base, "_forever_", "WTF", "Account", "ACC", "93", f"{ALT_NAME}-Somerealm", "SavedVariables")
    os.makedirs(sv2)
    alt = os.path.join(sv2, "ClaudeSync.lua")
    with open(alt, "w", encoding="utf-8") as fh:
        fh.write(CHARACTER.replace('"Testchar"', f'"{ALT_NAME}"').replace('["level"] = 12', '["level"] = 7'))
    os.utime(alt, (1, 1))


def write_database(path: str) -> None:
    con = sqlite3.connect(path)
    con.executescript(build_db.SCHEMA)
    j = json.dumps
    con.execute("insert into zones values(14, 'Durotar')")
    con.execute("insert into quests(id, name, level, min_level, zone, objectives_text, starter_npcs, ender_npcs, "
                "next_in_chain, xp, raw) values(?,?,?,?,?,?,?,?,?,?,?)",
                (9001, "The Test Quest", 5, 3, 14, "Kill 8 Test Boars and bring a Test Tusk.", j([100]), j([101]),
                 9002, 450, j({"objectives": {"1": [[200]], "3": [[300]]}, "preQuestSingle": [9000]})))
    con.execute("insert into quests(id, name, level, min_level, zone, raw) values(9002, 'Test Quest Two', 6, 4, 14, '{}')")
    con.execute("insert into quests(id, name, level, min_level, zone, raw) values(9000, 'Test Quest Zero', 4, 2, 14, '{}')")
    spawns = j({"14": [[50.0, 60.0], [52.0, 62.0]]})
    con.execute("insert into npcs(id, name, subname, min_level, max_level, quest_starts, spawns, raw) "
                "values(100, 'Givera Testwood', 'Quartermaster', 10, 10, ?, ?, '{}')", (j([9001]), spawns))
    con.execute("insert into npcs(id, name, min_level, max_level, quest_ends, spawns, raw) "
                "values(101, 'Endo Testwood', 12, 12, ?, ?, '{}')", (j([9001]), spawns))
    con.execute("insert into npcs(id, name, min_level, max_level, spawns, raw) "
                "values(200, 'Test Boar', 3, 4, ?, '{}')", (spawns,))
    con.execute("insert into items(id, name, item_level, required_level, npc_drops, raw) "
                "values(300, 'Test Tusk', 1, 0, ?, '{}')", (j([200]),))
    con.execute("insert into items(id, name, item_level, required_level, quest_rewards, raw) "
                "values(301, 'Test Sword', 9, 4, ?, '{}')", (j([9001]),))
    con.execute("insert into item_drops values(300, 200, 45.5)")
    con.execute("insert into objects(id, name, spawns, raw) values(400, 'Test Chest', ?, '{}')", (spawns,))
    con.execute("insert into meta values('source', 'test')")
    con.commit()
    con.close()


def meta(version="2026-07-28", capabilities=True):
    m = {"io.modelcontextprotocol/protocolVersion": version}
    if capabilities:
        m["io.modelcontextprotocol/clientCapabilities"] = {}
    return m


def call(name, arguments=None, rid=1):
    params = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    return {"jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": params}


class Fixture:
    @classmethod
    def make_fixture(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.wow = os.path.join(cls.tmp.name, "wow")
        write_wow_tree(cls.wow)
        cls.empty_wow = os.path.join(cls.tmp.name, "empty")
        os.makedirs(os.path.join(cls.empty_wow, "_forever_"))
        cls.db = os.path.join(cls.tmp.name, "wow.sqlite")
        write_database(cls.db)
        cls.missing_db = os.path.join(cls.tmp.name, "nothing-here.sqlite")


class DispatchTest(Fixture, unittest.TestCase):
    """Calls the dispatch function directly, in this process."""

    @classmethod
    def setUpClass(cls):
        cls.make_fixture()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.old_env = os.environ.get("WCS_WOW_PATH")
        self.old_db = gamedata.DB_PATH
        os.environ["WCS_WOW_PATH"] = self.wow
        gamedata.DB_PATH = self.db

    def tearDown(self):
        gamedata.DB_PATH = self.old_db
        if self.old_env is None:
            os.environ.pop("WCS_WOW_PATH", None)
        else:
            os.environ["WCS_WOW_PATH"] = self.old_env

    def handle(self, msg):
        return mcp_server.handle_message(msg)

    def tool(self, name, arguments=None):
        resp = self.handle(call(name, arguments))
        self.assertNotIn("error", resp, resp)
        return resp["result"]

    def ok(self, name, arguments=None):
        result = self.tool(name, arguments)
        self.assertFalse(result["isError"], result)
        data = result["structuredContent"]
        self.assertEqual(json.loads(result["content"][0]["text"]), data)
        return data

    def tool_error(self, name, arguments=None):
        result = self.tool(name, arguments)
        self.assertTrue(result["isError"], result)
        self.assertNotIn("structuredContent", result)
        return result["content"][0]["text"]

    # --- lifecycle -------------------------------------------------------------------------------------
    def test_initialize_echoes_a_supported_version(self):
        for version in mcp_server.LEGACY_VERSIONS:
            resp = self.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                "params": {"protocolVersion": version, "capabilities": {},
                                           "clientInfo": {"name": "t", "version": "1"}}})
            self.assertEqual(resp["result"]["protocolVersion"], version)
            self.assertIn("tools", resp["result"]["capabilities"])
            self.assertEqual(resp["result"]["serverInfo"]["name"], "wow-claude-sync")
            self.assertTrue(resp["result"]["instructions"])

    def test_initialize_answers_latest_for_unknown_version(self):
        resp = self.handle({"jsonrpc": "2.0", "id": "a", "method": "initialize",
                            "params": {"protocolVersion": "1999-01-01", "capabilities": {}}})
        self.assertEqual(resp["id"], "a")
        self.assertEqual(resp["result"]["protocolVersion"], mcp_server.LEGACY_VERSIONS[0])

    def test_initialize_without_version_is_invalid_params(self):
        resp = self.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(resp["error"]["code"], -32602)

    def test_notifications_get_no_response(self):
        self.assertIsNone(self.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertIsNone(self.handle({"jsonrpc": "2.0", "method": "notifications/cancelled",
                                       "params": {"requestId": 1}}))
        self.assertIsNone(self.handle({"jsonrpc": "2.0", "method": "something/unknown"}))

    def test_ping(self):
        resp = self.handle({"jsonrpc": "2.0", "id": 7, "method": "ping"})
        self.assertEqual(resp["id"], 7)
        self.assertEqual(resp["result"].get("resultType"), "complete")

    def test_unknown_method(self):
        resp = self.handle({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
        self.assertEqual(resp["error"]["code"], -32601)

    def test_invalid_requests(self):
        self.assertEqual(self.handle([])["error"]["code"], -32600)
        self.assertEqual(self.handle({"jsonrpc": "2.0", "id": 3})["error"]["code"], -32600)
        self.assertEqual(self.handle({"jsonrpc": "1.0", "id": 3, "method": "ping"})["error"]["code"], -32600)
        bad_params = self.handle({"jsonrpc": "2.0", "id": 4, "method": "tools/list", "params": [1]})
        self.assertEqual(bad_params["error"]["code"], -32602)
        # A response sent by the client (we never send requests) is ignored.
        self.assertIsNone(self.handle({"jsonrpc": "2.0", "id": 5, "result": {}}))

    def test_malformed_json_line(self):
        resp = mcp_server.handle_line(b'{"jsonrpc": "2.0", "id": 1, "method": ')
        self.assertEqual(resp["error"]["code"], -32700)
        self.assertIsNone(resp["id"])
        self.assertEqual(mcp_server.handle_line(b"\xff\xfe")["error"]["code"], -32700)
        self.assertIsNone(mcp_server.handle_line(b"   \r\n"))

    # --- modern (stateless, per-request _meta) -----------------------------------------------------------
    def test_server_discover(self):
        resp = self.handle({"jsonrpc": "2.0", "id": "d", "method": "server/discover", "params": {"_meta": meta()}})
        result = resp["result"]
        self.assertEqual(result["resultType"], "complete")
        self.assertEqual(result["supportedVersions"][0], "2026-07-28")
        self.assertIn("2025-11-25", result["supportedVersions"])
        self.assertIn("tools", result["capabilities"])
        self.assertEqual(result["_meta"]["io.modelcontextprotocol/serverInfo"]["name"], "wow-claude-sync")
        self.assertGreaterEqual(result["ttlMs"], 0)
        self.assertIn(result["cacheScope"], ("public", "private"))

    def test_modern_request_carries_server_info(self):
        resp = self.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": meta()}})
        self.assertEqual(resp["result"]["_meta"]["io.modelcontextprotocol/serverInfo"]["version"],
                         mcp_server.VERSION)

    def test_modern_unsupported_version(self):
        resp = self.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list",
                            "params": {"_meta": meta("1900-01-01")}})
        self.assertEqual(resp["error"]["code"], -32022)
        self.assertEqual(resp["error"]["data"]["requested"], "1900-01-01")
        self.assertIn("2026-07-28", resp["error"]["data"]["supported"])

    def test_modern_missing_capabilities_is_invalid_params(self):
        resp = self.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list",
                            "params": {"_meta": meta(capabilities=False)}})
        self.assertEqual(resp["error"]["code"], -32602)

    # --- tools/list ----------------------------------------------------------------------------------
    def test_tools_list_shape(self):
        result = self.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]
        names = [t["name"] for t in result["tools"]]
        self.assertEqual(names, ["get_character", "get_quest_log", "quest_status", "lookup", "list_characters"])
        for t in result["tools"]:
            self.assertRegex(t["name"], r"^[A-Za-z0-9_.-]{1,128}$")
            self.assertTrue(t["description"])
            self.assertEqual(t["inputSchema"]["type"], "object")
            self.assertIs(t["annotations"]["readOnlyHint"], True)
        lookup = next(t for t in result["tools"] if t["name"] == "lookup")
        self.assertEqual(lookup["inputSchema"]["properties"]["kind"]["enum"], ["quest", "npc", "item", "object"])
        self.assertEqual(sorted(lookup["inputSchema"]["required"]), ["kind", "query"])
        self.assertNotIn("sql", " ".join(names))

    # --- tools/call: protocol errors -----------------------------------------------------------------
    def test_unknown_tool_is_invalid_params(self):
        self.assertEqual(self.handle(call("run_sql", {}))["error"]["code"], -32602)

    def test_arguments_must_be_an_object(self):
        self.assertEqual(self.handle(call("get_character", ["x"]))["error"]["code"], -32602)
        resp = self.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {}})
        self.assertEqual(resp["error"]["code"], -32602)

    # --- get_character -------------------------------------------------------------------------------
    def test_get_character(self):
        d = self.ok("get_character")
        self.assertEqual((d["name"], d["realm"], d["class"], d["race"], d["level"]),
                         ("Testchar", "Testrealm", "Warrior", "Orc", 12))
        self.assertEqual((d["xp"], d["xpMax"]), (500, 7000))
        self.assertEqual(d["money"], 123456)
        self.assertEqual(d["gold"], 12.35)
        self.assertEqual((d["zone"], d["subzone"], d["x"], d["y"]), ("Durotar", "Razor Hill", 52.5, 43.1))
        self.assertEqual([s["name"] for s in d["skills"]], ["Swords"])
        self.assertEqual([t["name"] for t in d["talents"]["tabs"][0]["talents"]], ["Improved Heroic Strike"])
        self.assertEqual(d["talents"]["unspent"], 2)
        self.assertEqual(d["gear"][0]["name"], "Test Sword")
        self.assertEqual(d["bags"][0]["count"], 7)
        self.assertEqual(d["actions"][0]["key"], "1")
        self.assertEqual(d["date"], "2026-01-02 03:04:05")
        self.assertEqual(d["reason"], "reload")
        self.assertIsInstance(d["ageSeconds"], int)
        self.assertGreater(d["ageSeconds"], 0)
        self.assertEqual(d["errors"], [])
        self.assertEqual(d["completedCount"], 3)
        self.assertNotIn("completed", d)
        self.assertNotIn('"icon"', json.dumps(d))

    def test_get_character_by_name_is_case_insensitive(self):
        self.assertEqual(self.ok("get_character", {"name": "ZOË"})["name"], ALT_NAME)

    def test_unknown_character(self):
        msg = self.tool_error("get_character", {"name": "Nobody"})
        self.assertIn("Nobody", msg)
        self.assertIn("Testchar", msg)

    def test_no_data_yet(self):
        os.environ["WCS_WOW_PATH"] = self.empty_wow
        for tool, args in (("get_character", {}), ("get_quest_log", {}), ("quest_status", {"quest": "1"})):
            self.assertIn("/reload", self.tool_error(tool, args))
        self.assertEqual(self.ok("list_characters")["characters"], [])

    def test_wrong_argument_type_is_a_tool_error(self):
        self.assertIn("name", self.tool_error("get_character", {"name": 5}))
        self.assertIn("nme", self.tool_error("get_character", {"nme": "Testchar"}))

    # --- get_quest_log -------------------------------------------------------------------------------
    def test_quest_log_enriched(self):
        d = self.ok("get_quest_log")
        self.assertFalse(d["databaseMissing"])
        first, unknown = d["quests"]
        self.assertEqual((first["id"], first["title"], first["zone"]), (9001, "The Test Quest", "Durotar"))
        self.assertEqual(first["objectives"], [{"text": "Test Boar slain: 3/8", "done": False}])
        self.assertTrue(first["inDatabase"])
        self.assertEqual(first["giver"]["name"], "Givera Testwood")
        self.assertEqual((first["giver"]["zone"], first["giver"]["x"], first["giver"]["y"]), ("Durotar", 51.0, 61.0))
        self.assertEqual(first["ender"]["name"], "Endo Testwood")
        kill = next(t for t in first["targets"] if t["how"] == "kill")
        self.assertEqual(kill["name"], "Test Boar")
        item = next(t for t in first["targets"] if t["how"] == "item")
        self.assertEqual(item["item"], "Test Tusk")
        self.assertEqual(item["from"][0]["rate"], 45.5)
        self.assertEqual(first["rewards"][0]["name"], "Test Sword")
        self.assertEqual(first["next"], {"id": 9002, "name": "Test Quest Two", "level": 6})
        self.assertEqual(first["prerequisites"], [{"id": 9000, "name": "Test Quest Zero", "level": 4}])
        self.assertEqual(first["xp"], 450)
        self.assertFalse(unknown["inDatabase"])

    def test_quest_log_without_database(self):
        gamedata.DB_PATH = self.missing_db
        d = self.ok("get_quest_log", {"name": "testchar"})
        self.assertTrue(d["databaseMissing"])
        self.assertIn("build_db.py", d["note"])
        self.assertEqual(d["quests"][0]["title"], "The Test Quest")
        self.assertNotIn("giver", d["quests"][0])

    # --- quest_status --------------------------------------------------------------------------------
    def test_quest_status_by_name(self):
        d = self.ok("quest_status", {"quest": "test quest"})
        states = {m["id"]: m["status"] for m in d["matches"]}
        self.assertEqual(states, {9001: "in_quest_log", 9002: "completed", 9000: "not_done"})

    def test_quest_status_by_id(self):
        d = self.ok("quest_status", {"quest": "9002"})
        self.assertEqual(d["matches"], [{"id": 9002, "name": "Test Quest Two", "level": 6, "status": "completed"}])

    def test_quest_status_by_id_without_database(self):
        gamedata.DB_PATH = self.missing_db
        d = self.ok("quest_status", {"quest": "2"})
        self.assertEqual(d["matches"][0]["status"], "completed")
        self.assertIn("build_db.py", self.tool_error("quest_status", {"quest": "Test"}))

    def test_quest_status_not_found(self):
        self.assertIn("No quest", self.tool_error("quest_status", {"quest": "Zzzz"}))
        self.assertIn("quest", self.tool_error("quest_status", {}))

    # --- lookup --------------------------------------------------------------------------------------
    def test_lookup_quest(self):
        d = self.ok("lookup", {"kind": "quest", "query": "9001"})
        q = d["matches"][0]
        self.assertEqual((q["name"], q["giver"]["name"], q["next"]["name"]), ("The Test Quest", "Givera Testwood",
                                                                           "Test Quest Two"))

    def test_lookup_npc(self):
        d = self.ok("lookup", {"kind": "npc", "query": "givera"})
        n = d["matches"][0]
        self.assertEqual((n["id"], n["name"], n["sub"], n["zone"]), (100, "Givera Testwood", "Quartermaster", "Durotar"))
        self.assertEqual(n["starts"], [{"id": 9001, "name": "The Test Quest", "level": 5}])
        boar = self.ok("lookup", {"kind": "npc", "query": "Test Boar"})["matches"][0]
        self.assertEqual(boar["drops"], [{"id": 300, "name": "Test Tusk", "rate": 45.5}])

    def test_lookup_item(self):
        tusk = self.ok("lookup", {"kind": "item", "query": "Test Tusk"})["matches"][0]
        self.assertEqual(tusk["sources"][0]["name"], "Test Boar")
        self.assertEqual(tusk["sources"][0]["how"], "drop")
        sword = self.ok("lookup", {"kind": "item", "query": "301"})["matches"][0]
        self.assertEqual(sword["rewardFrom"], [{"id": 9001, "name": "The Test Quest", "level": 5}])
        self.assertEqual((sword["itemLevel"], sword["requiredLevel"]), (9, 4))

    def test_lookup_object(self):
        d = self.ok("lookup", {"kind": "object", "query": "chest"})
        self.assertEqual((d["matches"][0]["name"], d["matches"][0]["x"]), ("Test Chest", 51.0))

    def test_lookup_errors(self):
        self.assertIn("Nothing", self.tool_error("lookup", {"kind": "npc", "query": "Nobody At All"}))
        self.assertIn("kind", self.tool_error("lookup", {"kind": "spell", "query": "x"}))
        self.assertIn("query", self.tool_error("lookup", {"kind": "npc"}))
        gamedata.DB_PATH = self.missing_db
        self.assertIn("build_db.py", self.tool_error("lookup", {"kind": "npc", "query": "x"}))

    # --- list_characters -----------------------------------------------------------------------------
    def test_list_characters(self):
        chars = self.ok("list_characters")["characters"]
        self.assertEqual([(c["name"], c["realm"], c["level"]) for c in chars],
                         [("Testchar", "Testrealm", 12), (ALT_NAME, "Somerealm", 7)])


class StdioTest(Fixture, unittest.TestCase):
    """Runs the real entry point as a subprocess and talks to it over pipes."""

    @classmethod
    def setUpClass(cls):
        cls.make_fixture()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_server(self, lines, wow=None, db=None):
        env = dict(os.environ, WCS_WOW_PATH=wow or self.wow, WCS_DB_PATH=db or self.db)
        env.pop("PYTHONIOENCODING", None)
        data = b"".join(line if isinstance(line, bytes) else (json.dumps(line, ensure_ascii=False) + "\n").encode()
                        for line in lines)
        proc = subprocess.run([sys.executable, SERVER], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertTrue(proc.stdout.endswith(b"\n") or not proc.stdout)
        self.assertNotIn(b"\r", proc.stdout)
        out = []
        for raw in proc.stdout.split(b"\n")[:-1]:
            out.append(json.loads(raw.decode("utf-8")))  # every line must be one valid JSON message
        return out

    def test_session(self):
        out = self.run_server([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            b"this is not json\n",
            {"jsonrpc": "2.0", "id": 3, "method": "ping"},
            call("get_character", {"name": ALT_NAME.lower()}, rid=4),
            call("get_quest_log", {}, rid=5),
            {"jsonrpc": "2.0", "id": 6, "method": "no/such/method"},
            (json.dumps(call("list_characters", rid=7)) + "\r\n").encode(),
        ])
        self.assertEqual(len(out), 8)  # the notification got no response
        self.assertEqual(out[0]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(len(out[1]["result"]["tools"]), 5)
        self.assertEqual(out[2]["error"]["code"], -32700)
        self.assertIsNone(out[2]["id"])
        self.assertEqual(out[3]["id"], 3)
        self.assertEqual(out[4]["result"]["structuredContent"]["name"], ALT_NAME)
        self.assertIn(ALT_NAME, out[4]["result"]["content"][0]["text"])
        self.assertEqual(out[5]["result"]["structuredContent"]["quests"][0]["giver"]["name"], "Givera Testwood")
        self.assertEqual(out[6]["error"]["code"], -32601)
        self.assertEqual(out[7]["id"], 7)
        self.assertEqual(len(out[7]["result"]["structuredContent"]["characters"]), 2)

    def test_raw_utf8_on_stdout(self):
        env = dict(os.environ, WCS_WOW_PATH=self.wow, WCS_DB_PATH=self.db)
        req = (json.dumps(call("get_character", {"name": ALT_NAME}), ensure_ascii=False) + "\n").encode("utf-8")
        proc = subprocess.run([sys.executable, SERVER], input=req, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, timeout=60)
        self.assertIn(ALT_NAME.encode("utf-8"), proc.stdout)

    def test_modern_session(self):
        out = self.run_server([
            {"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {"_meta": meta()}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "quest_status", "arguments": {"quest": "9002"}, "_meta": meta()}},
        ])
        self.assertIn("2026-07-28", out[0]["result"]["supportedVersions"])
        self.assertEqual(out[1]["result"]["structuredContent"]["matches"][0]["status"], "completed")

    def test_error_paths_over_stdio(self):
        out = self.run_server([call("get_character", rid=1), call("lookup", {"kind": "npc", "query": "x"}, rid=2)],
                              wow=self.empty_wow, db=self.missing_db)
        self.assertTrue(out[0]["result"]["isError"])
        self.assertIn("/reload", out[0]["result"]["content"][0]["text"])
        self.assertTrue(out[1]["result"]["isError"])
        self.assertIn("build_db.py", out[1]["result"]["content"][0]["text"])

    def test_exits_cleanly_on_empty_input(self):
        self.assertEqual(self.run_server([]), [])


if __name__ == "__main__":
    unittest.main()
