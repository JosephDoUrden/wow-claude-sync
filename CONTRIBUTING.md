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

## Pull requests

`main` is protected: every change goes through a pull request, all CI checks must pass, and pull requests
are squash-merged. Keep each pull request to one change, describe how you tested it (which client and version), and add an
entry under an `Unreleased` heading in [CHANGELOG.md](CHANGELOG.md).

## Supporting another client

1. Add its interface number to the `## Interface:` line in `addon/ClaudeSync/ClaudeSync.toc`.
2. Install with `-Flavour <folder name>`, `/reload`, then type `/claude` and check that no errors are printed.
3. Check the quest database: QuestieDB must have a `QuestieDB_<Flavour>.toc` with baked data.
