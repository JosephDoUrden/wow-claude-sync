"""Regression tests for parse_lua: the Lua literals other SavedVariables parsers have got wrong."""
import json
import os
import random
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "companion"))

from common import parse_lua  # noqa: E402


def val(src):
    return parse_lua("x = " + src)["x"]


SAMPLE = (
    '\ufeffClaudeSyncDB = {\r\n'
    '\t["player"] = {\r\n'
    '\t\t["name"] = "Th\\195\\169o",\r\n'
    '\t\t["realm"] = \'Pyrewood Village\',\r\n'
    '\t\t["x"] = -1.5e+10,\r\n'
    '\t\t["hex"] = 0x1F,\r\n'
    '\t\t["speed"] = -1.#IND,\r\n'
    '\t},\r\n'
    '\t["completed"] = {\r\n'
    '\t\t[0] = true,\r\n'
    '\t\t[312] = true,\r\n'
    '\t},\r\n'
    '\t["notes"] = {\r\n'
    '\t\t[[line -- one]], -- [1]\r\n'
    '\t\t"a \\"b\\" }=", -- [2]\r\n'
    '\t\t--[[ block ]] {}, -- [3]\r\n'
    '\t},\r\n'
    '}\r\n'
    'ClaudeSyncOther = nil\r\n'
)


def parses_or_value_error(test, src):
    try:
        parse_lua(src)
    except ValueError:
        pass
    except Exception as exc:  # noqa: BLE001 - any other type is the bug under test
        test.fail(f"{type(exc).__name__}: {exc} for {src!r}")


class NumberTest(unittest.TestCase):
    def test_hex(self):
        self.assertEqual(val("0x1F"), 31)
        self.assertEqual(val("0X1f"), 31)
        self.assertEqual(val("-0x10"), -16)

    def test_exponent(self):
        self.assertEqual(val("1e3"), 1000.0)
        self.assertEqual(val("1E-2"), 0.01)
        self.assertEqual(val("-1.5e+10"), -1.5e10)

    def test_bare_decimals(self):
        self.assertEqual(val(".5"), 0.5)
        self.assertEqual(val("-.5"), -0.5)
        self.assertEqual(val("5."), 5.0)
        self.assertIsInstance(val("5."), float)

    def test_negative_and_large(self):
        self.assertEqual(val("-42"), -42)
        self.assertEqual(val("-0.25"), -0.25)
        self.assertEqual(val("123456789012345678901234567890"), 123456789012345678901234567890)

    def test_non_finite_tokens_become_none(self):
        for tok in ("inf", "-inf", "nan", "-nan", "nan(ind)", "-nan(ind)", "1.#INF", "-1.#INF",
                    "1.#IND", "-1.#IND", "1.#QNAN", "-1.#QNAN", "1.#INF00", "1e999", "-1e999"):
            with self.subTest(tok=tok):
                self.assertIsNone(val(tok))
        db = parse_lua("x = { 1, inf, -1.#IND, 2 }")
        self.assertEqual(db["x"], [1, None, None, 2])
        json.dumps(db, allow_nan=False)

    def test_junk_after_number_is_an_error(self):
        for src in ("1abc", "0x", "1.2.3", "infinity", "nano"):
            with self.subTest(src=src), self.assertRaises(ValueError):
                val(src)


class StringTest(unittest.TestCase):
    def test_simple_escapes(self):
        self.assertEqual(val(r'"a\"b\'c\\d"'), "a\"b'c\\d")
        self.assertEqual(val(r'"\n\t\r\a\b\f\v"'), "\n\t\r\a\b\f\v")

    def test_decimal_escapes(self):
        self.assertEqual(val(r'"\65\066x\0"'), "ABx\0")
        self.assertEqual(val(r'"\0659"'), "A9")  # at most three digits

    def test_utf8_decimal_escapes_decode_to_one_character(self):
        self.assertEqual(val(r'"a\226\128\147b"'), "a–b")
        self.assertEqual(val(r'"Th\195\169o"'), "Théo")
        self.assertEqual(val('"Théo \\226\\128\\147 é"'), "Théo – é")

    def test_invalid_utf8_escape_is_replaced_not_fatal(self):
        self.assertEqual(val(r'"a\255b"'), "a�b")

    def test_decimal_escape_too_large(self):
        with self.assertRaises(ValueError):
            val(r'"\256"')

    def test_backslash_newline(self):
        self.assertEqual(val('"a\\\nb"'), "a\nb")
        self.assertEqual(val('"a\\\r\nb"'), "a\nb")

    def test_single_quotes(self):
        self.assertEqual(val("'say \"hi\"'"), 'say "hi"')
        self.assertEqual(val(r"'it\'s'"), "it's")

    def test_tricky_contents(self):
        self.assertEqual(parse_lua('x = { "a -- b", "]]", "}", "=", "" }')["x"], ["a -- b", "]]", "}", "=", ""])
        self.assertEqual(val('""'), "")

    def test_long_strings(self):
        self.assertEqual(val("[[a]b]]"), "a]b")
        self.assertEqual(val("[[\nline1\nline2]]"), "line1\nline2")
        self.assertEqual(val("[[\r\nx\r\ny]]"), "x\ny")
        self.assertEqual(val("[==[a]]b]=]c\n]==]"), "a]]b]=]c\n")
        self.assertEqual(val("[[]]"), "")
        self.assertEqual(val(r"[[no \n escapes]]"), r"no \n escapes")
        self.assertEqual(parse_lua("x = { [[a]], [=[b]=] }")["x"], ["a", "b"])

    def test_unfinished_strings(self):
        for src in ('"abc', "'abc", '"abc\\', "[[abc", "[==[abc]=]"):
            with self.subTest(src=src), self.assertRaises(ValueError):
                val(src)


class CommentTest(unittest.TestCase):
    def test_trailing_index_comments(self):
        self.assertEqual(parse_lua("x = {\n\t1, -- [1]\n\t2, -- [2]\n}")["x"], [1, 2])

    def test_block_comments(self):
        self.assertEqual(parse_lua("x = { 1, --[[ a\n}, b ]] 2, --[==[ ]] ]==] 3 }")["x"], [1, 2, 3])

    def test_comment_at_end_of_file(self):
        self.assertEqual(parse_lua("x = 1 -- done"), {"x": 1})
        self.assertEqual(parse_lua("x = 1\n--[[ done ]]"), {"x": 1})

    def test_unfinished_block_comment(self):
        with self.assertRaises(ValueError):
            parse_lua("x = 1 --[[ never closed\ny = 2")


class TableTest(unittest.TestCase):
    def test_separators(self):
        self.assertEqual(val("{ 1, 2, }"), [1, 2])
        self.assertEqual(val("{ 1; 2; }"), [1, 2])
        self.assertEqual(val("{ a = 1; b = 2, }"), {"a": 1, "b": 2})

    def test_missing_separator_is_an_error(self):
        with self.assertRaises(ValueError):
            val("{ 1 2 }")

    def test_nested_empties(self):
        self.assertEqual(val("{ {}, { {} }, { [\"a\"] = {} } }"), [[], [[]], {"a": []}])

    def test_mixed_parts(self):
        self.assertEqual(val('{ "a", "b", n = 2 }'), {1: "a", 2: "b", "n": 2})

    def test_integer_keys(self):
        self.assertEqual(val('{ [1] = "a", [3] = "c" }'), {1: "a", 3: "c"})
        self.assertEqual(val('{ [0] = "z", [1] = "a" }'), {0: "z", 1: "a"})
        self.assertEqual(val('{ [-1] = "m" }'), {-1: "m"})
        self.assertEqual(val('{ [2] = "b", [1] = "a" }'), ["a", "b"])

    def test_float_keys_normalise_like_lua(self):
        self.assertEqual(val('{ [1.0] = "a", [2] = "b" }'), ["a", "b"])
        self.assertEqual(val('{ [1.5] = "a" }'), {1.5: "a"})

    def test_numeric_string_keys_stay_strings(self):
        d = val('{ ["1"] = "s", [1] = "n" }')
        self.assertEqual(d, {"1": "s", 1: "n"})
        self.assertEqual(val('{ ["1"] = "s" }'), {"1": "s"})

    def test_boolean_keys(self):
        d = val('{ [true] = "t", [false] = "f", [1] = "one" }')
        self.assertEqual(d, {"true": "t", "false": "f", 1: "one"})
        self.assertEqual(val('{ [true] = 1 }'), {"true": 1})

    def test_bad_keys(self):
        for src in ("{ [nil] = 1 }", "{ [{}] = 1 }", "{ [1] 2 }", "{ [1 = 2 }"):
            with self.subTest(src=src), self.assertRaises(ValueError):
                val(src)

    def test_keyword_like_identifiers(self):
        self.assertEqual(val("{ nil_value = 1, trueish = 2, end1 = 3, true_count = 4, falsey = 5 }"),
                         {"nil_value": 1, "trueish": 2, "end1": 3, "true_count": 4, "falsey": 5})
        self.assertEqual(val("{ true, false, nil }"), [True, False, None])

    def test_keyword_prefix_values_are_errors(self):
        for src in ("truely", "falsehood", "nil_value", "{ truely }"):
            with self.subTest(src=src), self.assertRaises(ValueError):
                val(src)

    def test_deep_nesting(self):
        src = "x = " + "{" * 500 + "}" * 500
        try:
            v = parse_lua(src)["x"]
            for _ in range(499):
                v = v[0]
            self.assertEqual(v, [])
        except ValueError:
            pass


class FileTest(unittest.TestCase):
    def test_several_assignments(self):
        self.assertEqual(parse_lua("a = 1\nb = { 2 }\nc = \"x\"; d = nil"), {"a": 1, "b": [2], "c": "x", "d": None})

    def test_bom_and_crlf(self):
        db = parse_lua(SAMPLE)
        self.assertEqual(db["ClaudeSyncDB"]["player"]["name"], "Théo")
        self.assertEqual(db["ClaudeSyncDB"]["player"]["realm"], "Pyrewood Village")
        self.assertEqual(db["ClaudeSyncDB"]["player"]["hex"], 31)
        self.assertIsNone(db["ClaudeSyncDB"]["player"]["speed"])
        self.assertEqual(db["ClaudeSyncDB"]["completed"], {0: True, 312: True})
        self.assertEqual(db["ClaudeSyncDB"]["notes"], ["line -- one", 'a "b" }=', []])
        self.assertIsNone(db["ClaudeSyncOther"])
        self.assertEqual(parse_lua("\ufeffx = 1\r\n"), {"x": 1})

    def test_empty_files(self):
        self.assertEqual(parse_lua(""), {})
        self.assertEqual(parse_lua("\ufeff"), {})
        self.assertEqual(parse_lua("  -- nothing\n"), {})

    def test_garbage_is_a_value_error(self):
        for src in ("x", "x =", "= 1", "x = }", "x = {", "x = { a = }", "1 = 2", "x = @"):
            with self.subTest(src=src), self.assertRaises(ValueError):
                parse_lua(src)

    def test_every_truncation_parses_or_raises_value_error(self):
        start = time.perf_counter()
        for sample in (SAMPLE, SAMPLE[1:]):  # with and without the BOM
            for i in range(len(sample) + 1):
                parses_or_value_error(self, sample[:i])
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_seeded_fuzz(self):
        rng = random.Random(20261210)
        raw = SAMPLE[1:].encode("utf-8")
        alphabet = b'{}[]"\'\\=-,;.#0123456789eExXinfa \n\r\t\x00\xff\xe2\x80\x93'
        start = time.perf_counter()
        for _ in range(400):
            buf = bytearray(raw)
            for _ in range(rng.randint(1, 6)):
                op, i = rng.randrange(3), rng.randrange(len(buf) + 1)
                b = alphabet[rng.randrange(len(alphabet))] if rng.random() < 0.7 else rng.randrange(256)
                if op == 0 and i < len(buf):
                    buf[i] = b
                elif op == 1:
                    buf.insert(i, b)
                elif i < len(buf):
                    del buf[i]
            parses_or_value_error(self, buf.decode("utf-8", errors="replace"))
        self.assertLess(time.perf_counter() - start, 1.0)


if __name__ == "__main__":
    unittest.main()
