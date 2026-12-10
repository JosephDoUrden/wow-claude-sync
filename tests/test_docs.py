"""Keep docs/what-the-addon-reads.md in step with the game API the add-on declares in .luacheckrc."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUACHECKRC = os.path.join(ROOT, ".luacheckrc")
DOC = os.path.join(ROOT, "docs", "what-the-addon-reads.md")
LUA = os.path.join(ROOT, "addon", "ClaudeSync", "ClaudeSync.lua")

API_NAME = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def read_globals():
    block = re.search(r"read_globals\s*=\s*\{(.*?)\}", read(LUACHECKRC), re.S).group(1)
    block = re.sub(r"--[^\n]*", "", block)
    return set(re.findall(r'"([^"]+)"', block))


def section(doc, heading):
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", doc, re.M | re.S)
    if not match:
        raise AssertionError(f"missing section: {heading}")
    return match.group(1)


def backticked(text):
    return [t for t in re.findall(r"`([^`\n]+)`", text) if API_NAME.match(t)]


def api_column(table_section):
    """Backticked names in the second column ("Game API called") of the table's body rows."""
    names = []
    for line in table_section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) < 3 or set(cells[1]) <= set("- "):
            continue
        if cells[1] == "Game API called":
            continue
        names += backticked(cells[1])
    return names


def root(name):
    return name.split(".", 1)[0]


class WhatTheAddonReadsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.globals = read_globals()
        doc = read(DOC)
        cls.doc = doc
        cls.table_names = api_column(section(doc, "What it reads"))
        cls.when_names = [n for n in backticked(section(doc, "When it runs")) if root(n) in cls.globals]

    def test_luacheckrc_parsed(self):
        self.assertIn("CreateFrame", self.globals)
        self.assertGreater(len(self.globals), 50)

    def test_every_read_global_is_documented(self):
        for name in sorted(self.globals):
            with self.subTest(name=name):
                self.assertRegex(self.doc, rf"`{re.escape(name)}(?:\.\w+)*`")

    def test_every_read_global_is_listed_once_in_reads_or_when(self):
        listed = self.table_names + self.when_names
        self.assertEqual({root(n) for n in listed}, self.globals)
        repeated = sorted({n for n in listed if listed.count(n) > 1})
        self.assertEqual(repeated, [], "listed more than once")

    def test_reads_table_names_only_declared_api(self):
        self.assertTrue(self.table_names)
        unknown = sorted(n for n in self.table_names if root(n) not in self.globals)
        self.assertEqual(unknown, [], "not in .luacheckrc read_globals")

    def test_listed_names_are_in_the_addon(self):
        lua = read(LUA)
        for name in self.table_names + self.when_names:
            with self.subTest(name=name):
                self.assertRegex(lua, rf"(?<![\w.]){re.escape(name)}(?!\w)")


if __name__ == "__main__":
    unittest.main()
