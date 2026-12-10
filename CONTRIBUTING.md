# Contributing

Thanks for helping. A few ground rules keep the project easy to install for everyone:

- **Python: standard library only**, compatible with 3.10+. No `requirements.txt`.
- **The add-on must never throw.** Wrap new snapshot sections in `try(...)` in `ClaudeSync.lua`, and prefer
  modern APIs with classic fallbacks, because each WoW client exposes a different set.
- **Privacy first.** The server stays on `127.0.0.1`, the dashboard loads nothing from the internet, and no
  personal data (SavedVariables, `config.json`, `data/`) goes into commits, issues or test fixtures. Use
  made-up characters in tests.
- **No Blizzard artwork in the repository.** Icons are downloaded and cached on each user's machine.
- **UK English** in code, comments, UI text and documentation.

## Development

```powershell
python -m unittest discover -s tests -v   # tests
python companion\server.py --port 8140    # run a second server next to the installed one
```

The add-on is plain Lua with no build step: after editing it, run `scripts\install.ps1 -SkipDatabase` to
copy it into the game, then `/reload`.

Lua: the add-on is checked with [luacheck](https://github.com/lunarmodules/luacheck) (configuration in
`.luacheckrc`) and tested headlessly against a stub of the WoW API in `tests/lua/`, in a classic and a modern
API profile. Both need only Lua 5.1 (or LuaJIT) and luacheck:

```sh
luacheck addon            # lint; declare any new WoW API you call in .luacheckrc
lua tests/lua/run.lua     # headless add-on tests
```

## Pull requests

`main` is protected: every change goes through a pull request, all CI checks must pass, and pull requests
are squash-merged. Keep each pull request to one change, describe how you tested it (which client and version), and add an
entry under an `Unreleased` heading in [CHANGELOG.md](CHANGELOG.md).

## Releasing

The version is written in one place: `## Version:` in `addon/ClaudeSync/ClaudeSync.toc`. The add-on reads it
from the client at run time and the companion reads it from the .toc, so do not repeat it anywhere else.

1. In a pull request, bump `## Version:` and rename `## [Unreleased]` in `CHANGELOG.md` to
   `## [x.y.z] - YYYY-MM-DD`, adding an empty `## [Unreleased]` above it.
2. After it is merged, tag that commit and push the tag:
   ```sh
   git tag -s vx.y.z -m "vx.y.z" && git push origin vx.y.z
   ```
3. The [release workflow](.github/workflows/release.yml) checks that the tag matches the .toc, runs the tests,
   builds `ClaudeSync-x.y.z.zip` (a `ClaudeSync/` folder to unzip into `Interface\AddOns`) and publishes a
   GitHub release with that version's changelog section as its notes.

To try the workflow without releasing, run it from the Actions tab (Run workflow): it builds the zip and
uploads it as a workflow artifact. Locally: `python scripts/release.py build` and
`python scripts/release.py notes x.y.z`.

## Supporting another client

1. Add its interface number to the `## Interface:` line in `addon/ClaudeSync/ClaudeSync.toc`.
2. Install with `-Flavour <folder name>`, `/reload`, then type `/claude` and check that no errors are printed.
3. Check the quest database: QuestieDB must have a `QuestieDB_<Flavour>.toc` with baked data.
