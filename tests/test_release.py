"""Tests for the single version number and scripts/release.py."""
import io
import os
import re
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "companion"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import common  # noqa: E402
import release  # noqa: E402

TOC = os.path.join(ROOT, "addon", "ClaudeSync", "ClaudeSync.toc")
# https://semver.org/#is-there-a-suggested-regular-expression-regex-to-check-a-semver-string
SEMVER = re.compile(
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?"
)


def toc_version():
    with open(TOC, encoding="utf-8") as fh:
        return re.search(r"^## Version: (.+)$", fh.read(), re.M).group(1).strip()


class VersionTest(unittest.TestCase):
    def test_helper_reads_the_toc(self):
        self.assertEqual(common.addon_version(), toc_version())

    def test_toc_version_is_semver(self):
        self.assertRegex(toc_version(), rf"^{SEMVER.pattern}$")

    def test_missing_toc_falls_back(self):
        self.assertEqual(common.addon_version(os.path.join(ROOT, "no-such.toc")), "0.0.0+unknown")

    def test_toc_without_version_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.toc")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("## Title: X\n")
            self.assertEqual(common.addon_version(path), "0.0.0+unknown")

    def test_servers_report_the_toc_version(self):
        import mcp_server
        import server
        self.assertEqual(server.VERSION, toc_version())
        self.assertEqual(mcp_server.SERVER_INFO["version"], toc_version())

    def test_version_is_written_only_in_the_toc(self):
        version = toc_version()
        pattern = re.compile(rf"(?<![\w.]){re.escape(version)}(?![\w.+-])")
        offenders = []
        for top in ("addon", "companion"):
            for dirpath, dirnames, filenames in os.walk(os.path.join(ROOT, top)):
                dirnames[:] = [d for d in dirnames if d != "__pycache__"]
                for name in filenames:
                    path = os.path.join(dirpath, name)
                    if path == TOC:
                        continue
                    with open(path, encoding="utf-8", errors="replace") as fh:
                        if pattern.search(fh.read()):
                            offenders.append(os.path.relpath(path, ROOT))
        self.assertEqual(offenders, [], f"{version} is hard-coded; read it from the .toc instead")

    def test_changelog_has_a_section_for_the_toc_version(self):
        self.assertTrue(release.notes(toc_version()).strip())


class ReleaseScriptTest(unittest.TestCase):
    def test_build_zip_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = release.build(tmp)
            self.assertEqual(os.path.basename(path), f"ClaudeSync-{toc_version()}.zip")
            with zipfile.ZipFile(path) as zf:
                self.assertEqual(sorted(zf.namelist()), ["ClaudeSync/ClaudeSync.lua", "ClaudeSync/ClaudeSync.toc"])
                with open(TOC, "rb") as fh:
                    self.assertEqual(zf.read("ClaudeSync/ClaudeSync.toc"), fh.read())
                self.assertIsNone(zf.testzip())

    def test_build_is_reproducible(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            with open(release.build(a), "rb") as fa, open(release.build(b), "rb") as fb:
                self.assertEqual(fa.read(), fb.read())

    def test_build_takes_only_the_files_the_toc_lists(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as out:
            with open(os.path.join(src, "ClaudeSync.toc"), "w", encoding="utf-8") as fh:
                fh.write("## Version: 1.0.0\n# a comment\n\nCore.lua\nsub\\Extra.lua\n")
            os.makedirs(os.path.join(src, "sub"))
            for f in ("Core.lua", os.path.join("sub", "Extra.lua"), ".DS_Store", "notes.txt"):
                open(os.path.join(src, f), "w").close()
            with zipfile.ZipFile(release.build(out, src, "1.0.0")) as zf:
                self.assertEqual(sorted(zf.namelist()),
                                 ["ClaudeSync/ClaudeSync.toc", "ClaudeSync/Core.lua", "ClaudeSync/sub/Extra.lua"])

    def test_build_fails_when_a_listed_file_is_missing(self):
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as out:
            with open(os.path.join(src, "ClaudeSync.toc"), "w", encoding="utf-8") as fh:
                fh.write("## Version: 1.0.0\nMissing.lua\n")
            with self.assertRaisesRegex(release.ReleaseError, "Missing.lua"):
                release.build(out, src, "1.0.0")

    def test_notes_for_a_released_version(self):
        text = release.notes("0.2.0")
        self.assertTrue(text.startswith("### Added"), text[:40])
        self.assertIn("-SkipIcons", text)
        self.assertIn("Python 3.10 or newer is required", text)
        self.assertNotIn("## [", text)
        self.assertNotIn("AGENTS.md", text)  # 0.1.0's section

    def test_notes_for_a_missing_version(self):
        with self.assertRaisesRegex(release.ReleaseError, "9.9.9"):
            release.notes("9.9.9")
        # "0.2" must not match the 0.2.0 heading
        with self.assertRaises(release.ReleaseError):
            release.notes("0.2")

    def test_notes_cli_fails_on_a_missing_version(self):
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(release.main(["notes", "9.9.9"]), 1)
        self.assertIn("no section", err.getvalue())


if __name__ == "__main__":
    unittest.main()
