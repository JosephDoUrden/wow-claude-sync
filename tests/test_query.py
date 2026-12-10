"""Tests for the command-line tool (companion/query.py): golden text output and --json."""
import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUERY = os.path.join(ROOT, "companion", "query.py")
sys.path.insert(0, os.path.join(ROOT, "companion"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gamedata  # noqa: E402
import mcp_server  # noqa: E402
import query  # noqa: E402
from test_mcp import ALT_NAME, Fixture, restore_env  # noqa: E402

SAVED_AT = 1700000000  # the "time" field of the made-up snapshot
NOW = SAVED_AT + 180

GOLDEN_ME = """\
Testchar (Testrealm) level 12 Orc Warrior
Saved: 2026-01-02 03:04:05 (reload), 3 min ago
XP 500/7000, rested 0
Gold 12.35g · Durotar / Razor Hill (52.5, 43.1)

Quest log:
  [5] The Test Quest (id 9001)
      [ ] Test Boar slain: 3/8
  [10] A Quest Nobody Knows (id 424242)
Completed quests: 3

Skills: Swords 40/60
Talents (Arms): Improved Heroic Strike 1/3
Unspent talent points: 2

Gear: MainHand=Test Sword
Bags: Linen Cloth x7
Action bars: 1[1]=Heroic Strike
"""

GOLDEN_QUEST = """
== [5] The Test Quest (id 9001) min L3, Durotar, XP 450
  Kill 8 Test Boars and bring a Test Tusk.
  Giver: Givera Testwood [L10] @ Durotar 51.0, 61.0
  Turn in: Endo Testwood [L12] @ Durotar 51.0, 61.0
  Kill: Test Boar [L3-4] @ Durotar 51.0, 61.0
  Collect: Test Tusk
      drop 45.5%: Test Boar [L3-4] @ Durotar 51.0, 61.0
  Requires: Test Quest Zero (9000)
  Next in chain: Test Quest Two (9002)
  Rewards: Test Sword (ilvl 9)
"""

GOLDEN_QUESTS_BY_NAME = """
== [4] Test Quest Zero (id 9000) min L2, Durotar, XP ?
  Giver: ?
  Turn in: ?
""" + GOLDEN_QUEST + """
== [6] Test Quest Two (id 9002) min L4, Durotar, XP ?
  Giver: ?
  Turn in: ?
"""

GOLDEN_OTHERS = {
    ("done", "9001"): "[5] The Test Quest (id 9001): in quest log\n",
    ("npc", "Givera"): "\nGivera Testwood [L10] @ Durotar 51.0, 61.0 (id 100) <Quartermaster>\n"
                       "  starts: [5] The Test Quest (9001)\n",
    ("item", "tusk"): "\n== Test Tusk (id 300) ilvl 1, requires L0\n  drop 45.5%: Test Boar [L3-4] @ Durotar 51.0, 61.0\n",
    ("object", "chest"): "Test Chest @ Durotar 51.0, 61.0 (id 400)\n",
    ("sql", "select id, name from zones"): "{'id': 14, 'name': 'Durotar'}\n",
}


class QueryTest(Fixture, unittest.TestCase):
    """Runs query.main() in this process, so the clock can be fixed."""

    @classmethod
    def setUpClass(cls):
        cls.make_fixture()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.old_env = {k: os.environ.get(k) for k in ("WCS_WOW_PATH", "WCS_FLAVOUR")}
        self.old_db = gamedata.DB_PATH
        os.environ.update(WCS_WOW_PATH=self.wow, WCS_FLAVOUR="_forever_")
        gamedata.DB_PATH = self.db
        query.con = None

    def tearDown(self):
        if query.con is not None:
            query.con.close()
            query.con = None
        gamedata.DB_PATH = self.old_db
        restore_env(self.old_env)

    def run_cli(self, *argv, now=NOW):
        out = io.StringIO()
        code = 0
        with mock.patch.object(sys, "argv", ["query.py", *argv]), mock.patch("time.time", return_value=now), \
                contextlib.redirect_stdout(out):
            try:
                query.main()
            except SystemExit as e:
                code = e.code
        return code, out.getvalue()

    def json_ok(self, *argv):
        code, out = self.run_cli(*argv)
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def json_error(self, *argv):
        code, out = self.run_cli(*argv)
        self.assertEqual(code, 1, out)
        body = json.loads(out)
        self.assertEqual(set(body), {"ok", "error"})
        self.assertIs(body["ok"], False)
        self.assertTrue(body["error"])
        return body["error"]

    # --- text output: unchanged apart from the age on the Saved line -------------------------------------
    def test_golden_me(self):
        self.assertEqual(self.run_cli("me"), (0, GOLDEN_ME))

    def test_golden_me_by_name(self):
        expected = GOLDEN_ME.replace("Testchar (Testrealm) level 12", f"{ALT_NAME} (Somerealm) level 7")
        self.assertEqual(self.run_cli("me", ALT_NAME.upper()), (0, expected))

    def test_me_age_wording(self):
        for delta, text in ((5, "just now"), (60, "1 min ago"), (3599, "59 min ago"), (3600, "1 hour ago"),
                            (7300, "2 hours ago"), (86400, "1 day ago"), (2 * 86400 + 5, "2 days ago")):
            _, out = self.run_cli("me", now=SAVED_AT + delta)
            self.assertEqual(out.splitlines()[1], f"Saved: 2026-01-02 03:04:05 (reload), {text}")

    def test_golden_quest(self):
        self.assertEqual(self.run_cli("quest", "9001"), (0, GOLDEN_QUEST))
        self.assertEqual(self.run_cli("quest", "test"), (0, GOLDEN_QUESTS_BY_NAME))

    def test_golden_other_commands(self):
        for argv, expected in GOLDEN_OTHERS.items():
            with self.subTest(argv=argv):
                self.assertEqual(self.run_cli(*argv), (0, expected))

    # --- --json ------------------------------------------------------------------------------------------
    def test_me_json_matches_the_mcp_tool(self):
        d = self.json_ok("me", "--json")
        with mock.patch("time.time", return_value=NOW):
            self.assertEqual(d, mcp_server.character_summary())
        self.assertEqual(d["name"], "Testchar")
        self.assertEqual(d["ageSeconds"], 180)

    def test_flag_can_go_anywhere_after_the_command(self):
        self.assertEqual(self.json_ok("me", "--json", ALT_NAME)["name"], ALT_NAME)
        self.assertEqual(self.json_ok("me", ALT_NAME, "--json")["name"], ALT_NAME)
        self.assertEqual(self.json_ok("done", "--json", "9001", ALT_NAME)["name"], ALT_NAME)

    def test_quests_json(self):
        d = self.json_ok("quests", "--json")
        with mock.patch("time.time", return_value=NOW):
            self.assertEqual(d, mcp_server.quest_log())
        self.assertEqual(d["quests"][0]["giver"]["name"], "Givera Testwood")

    def test_done_json(self):
        d = self.json_ok("done", "9001", "--json")
        self.assertEqual(d["matches"], [{"id": 9001, "name": "The Test Quest", "level": 5, "status": "in_quest_log"}])
        self.assertEqual(self.json_ok("done", "Test Quest Two", "--json")["matches"][0]["status"], "completed")

    def test_lookups_json(self):
        for kind, key in (("quest", "9001"), ("npc", "Givera"), ("item", "tusk"), ("object", "chest")):
            with self.subTest(kind=kind):
                self.assertEqual(self.json_ok(kind, key, "--json"), mcp_server.lookup(kind, key))
        self.assertEqual(self.json_ok("quest", "--json", "The", "Test", "Quest")["matches"][0]["id"], 9001)

    def test_sql_json_is_a_list_of_rows(self):
        self.assertEqual(self.json_ok("sql", "select id, name from zones", "--json"), [{"id": 14, "name": "Durotar"}])
        self.assertEqual(self.json_ok("sql", "select id from zones where id = 0", "--json"), [])

    def test_json_errors(self):
        self.assertIn("Nobody", self.json_error("me", "Nobody", "--json"))
        self.assertIn("Nothing found", self.json_error("npc", "nobody at all", "--json"))
        self.assertIn("no such table", self.json_error("sql", "select * from no_such_table", "--json"))
        self.assertIn("readonly", self.json_error("sql", "delete from zones", "--json"))
        self.assertIn("Unknown command", self.json_error("dance", "--json"))
        self.assertIn("Pass", self.json_error("done", "--json"))
        self.assertIn("Pass", self.json_error("quest", "--json"))
        self.assertIn("Pass", self.json_error("sql", "--json"))
        self.assertIn("Pass", self.json_error("--json"))

    def test_sql_json_blobs_become_hex(self):
        self.assertEqual(self.json_ok("sql", "select x'00ff' as b, null as n", "--json"), [{"b": "00ff", "n": None}])

    def test_unserialisable_answer_is_still_one_json_error(self):
        with mock.patch.object(mcp_server, "lookup", return_value={"x": object()}):
            self.assertIn("TypeError", self.json_error("item", "tusk", "--json"))

    def test_json_output_is_ascii(self):
        code, out = self.run_cli("me", ALT_NAME, "--json")
        self.assertEqual(code, 0)
        self.assertTrue(out.isascii(), out)
        self.assertEqual(json.loads(out)["name"], ALT_NAME)

    def test_json_without_database(self):
        gamedata.DB_PATH = self.missing_db
        self.assertIn("build_db.py", self.json_error("sql", "select 1", "--json"))
        self.assertIn("build_db.py", self.json_error("item", "tusk", "--json"))
        self.assertIs(self.json_ok("quests", "--json")["databaseMissing"], True)

    def test_json_without_characters(self):
        os.environ["WCS_WOW_PATH"] = self.empty_wow
        self.assertIn("/reload", self.json_error("me", "--json"))


class QuerySubprocessTest(Fixture, unittest.TestCase):
    """The real entry point: UTF-8 on stdout and exit codes."""

    @classmethod
    def setUpClass(cls):
        cls.make_fixture()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_query(self, *argv, encoding=None):
        env = dict(os.environ, WCS_WOW_PATH=self.wow, WCS_DB_PATH=self.db, WCS_FLAVOUR="_forever_")
        env.pop("PYTHONIOENCODING", None)
        if encoding:
            env["PYTHONIOENCODING"] = encoding
        return subprocess.run([sys.executable, QUERY, *argv], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              env=env, timeout=60)

    def test_json_survives_a_legacy_code_page(self):
        # A script on Windows that reads stdout as text decodes it with the locale code page, such as cp1252.
        for encoding in (None, "cp1252"):
            p = self.run_query("me", ALT_NAME, "--json", encoding=encoding)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(p.stdout.isascii(), p.stdout)
            self.assertEqual(json.loads(p.stdout.decode("cp1252"))["name"], ALT_NAME)

    def test_sql_blob_over_stdio(self):
        p = self.run_query("sql", "select x'00ff' as b, null as n", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, b"")
        self.assertEqual(json.loads(p.stdout), [{"b": "00ff", "n": None}])

    def test_error_exit_code(self):
        p = self.run_query("item", "--json", "no such item")
        self.assertEqual(p.returncode, 1)
        self.assertIs(json.loads(p.stdout.decode("utf-8"))["ok"], False)


if __name__ == "__main__":
    unittest.main()
