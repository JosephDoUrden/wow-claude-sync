"""Release helpers, used by .github/workflows/release.yml. Standard library only.

  python scripts/release.py version            print the version in the add-on's .toc
  python scripts/release.py build [--out DIR]  write DIR/ClaudeSync-<version>.zip (default DIR: dist)
  python scripts/release.py notes [VERSION]    print that version's CHANGELOG.md section (default: the .toc's)

The zip holds one folder, ClaudeSync/, with the .toc and the files it lists, so it can be unzipped straight
into Interface/AddOns.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "companion"))
from common import UNKNOWN_VERSION, addon_version  # noqa: E402

ADDON = "ClaudeSync"
ADDON_DIR = os.path.join(ROOT, "addon", ADDON)
CHANGELOG = os.path.join(ROOT, "CHANGELOG.md")


class ReleaseError(Exception):
    pass


def version() -> str:
    v = addon_version(os.path.join(ADDON_DIR, ADDON + ".toc"))
    if v == UNKNOWN_VERSION:
        raise ReleaseError(f"no '## Version:' line in {ADDON}.toc")
    return v


def addon_files(addon_dir: str = ADDON_DIR) -> list[str]:
    """The .toc and every file it loads, as paths relative to the add-on folder."""
    toc = ADDON + ".toc"
    files = [toc]
    with open(os.path.join(addon_dir, toc), encoding="utf-8-sig") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#"):
                files.append(line.replace("\\", "/"))
    for f in files:
        if not os.path.isfile(os.path.join(addon_dir, f)):
            raise ReleaseError(f"{toc} lists {f}, which does not exist")
    return files


def build(out_dir: str, addon_dir: str = ADDON_DIR, ver: str | None = None) -> str:
    ver = ver or version()
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{ADDON}-{ver}.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in addon_files(addon_dir):
            # Fixed timestamps so the same sources always give the same zip.
            info = zipfile.ZipInfo(f"{ADDON}/{f}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(os.path.join(addon_dir, f), "rb") as fh:
                zf.writestr(info, fh.read())
    return path


def notes(ver: str, changelog: str = CHANGELOG) -> str:
    """The body of the '## [ver] - date' section of the changelog."""
    with open(changelog, encoding="utf-8") as fh:
        text = fh.read()
    m = re.search(rf"^## \[{re.escape(ver)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    body = m.group(1).strip() if m else ""
    # Drop link reference definitions ([0.2.0]: https://...) that may trail the last section.
    body = re.sub(r"(?m)^\[[^\]]+\]:\s*\S+\s*$", "", body).strip()
    if not body:
        raise ReleaseError(f"CHANGELOG.md has no section (or an empty one) for {ver}")
    return body + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("version", help="print the .toc version")
    b = sub.add_parser("build", help="build the add-on zip")
    b.add_argument("--out", default=os.path.join(ROOT, "dist"))
    n = sub.add_parser("notes", help="print a version's changelog section")
    n.add_argument("version", nargs="?")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "version":
            print(version())
        elif args.cmd == "build":
            print(build(args.out))
        else:
            sys.stdout.write(notes(args.version or version()))
    except (ReleaseError, OSError) as e:
        print(f"release.py: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
