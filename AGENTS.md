# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor, Gemini CLI and others) working in this
repository. Human-facing documentation is in [README.md](README.md).

## What this project is

A World of Warcraft add-on (`addon/ClaudeSync`) that saves the player's character to the game's
SavedVariables file, plus a small standard-library Python companion (`companion/`) that reads that file,
enriches it with a local game database built from the player's installed QuestieDB, and serves a dashboard
and JSON API on `http://localhost:8137`. Windows only for now. No third-party Python packages.

## If the user asks you to install or set this up

Do these steps in order. Run commands from the repository root, in PowerShell.

1. **Check prerequisites.**
   - Windows is required.
   - Python 3.10 or newer: `py -3 --version` or `python --version`. If it is missing, ask the user before
     installing it (suggest `winget install Python.Python.3.12`), then open a new shell.
   - World of Warcraft: the installer looks for a folder containing `_forever_` (WoW Forever) on every drive.
     Other clients are untested: pass `-Flavour _classic_era_` (or similar) and expect to add that client's
     interface number to `addon/ClaudeSync/ClaudeSync.toc`.
   - Optional but recommended: the **Questie** add-on (it ships QuestieDB, the source of quest data). Without
     it the dashboard still works but quests have no givers, targets or coordinates.
2. **Run the installer** and read its output:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install.ps1 -NoBrowser
   ```
   Useful options: `-WowPath "D:\Games\World of Warcraft"`, `-Port 8140`, `-NoAutostart`, `-SkipDatabase`,
   `-SkipIcons`. A failed icon download is only a warning; rerun the installer later to retry.
   Exit codes: `0` success, `2` no Python, `3` WoW folder not found (ask the user where it is and pass
   `-WowPath`), `4` add-on copy denied (ask the user to rerun PowerShell as administrator), `5` database build
   failed, `6` port in use (rerun with `-Port`), `7` server did not start (read `server.log`).
3. **Verify**: `Invoke-RestMethod http://127.0.0.1:8137/api/health` should return `ok: True`.
   `database.quests` is in the thousands when QuestieDB was found, and `icons` is in the tens of thousands.
4. **Tell the user what only they can do**: fully restart the game client (new add-ons are not picked up by
   `/reload`), make sure **Claude Sync** is ticked in the AddOns list on the character screen, log in, then
   type `/reload`. After that, `/api/health` reports `characters: 1` or more and the dashboard at
   `http://localhost:8137` fills in.

The installer is idempotent: rerun it after `git pull` to update the add-on and rebuild the database.
To remove everything: `scripts\uninstall.ps1 -RemoveAddon -RemoveData`.

Do not run the installer with administrator rights unless step 4 of it failed, do not change Windows security
settings, and do not install other add-ons without asking the user.

## If the user asks about their character or the game

Prefer live data over memory: quest names, NPC names and coordinates must come from these tools.
The game writes data only on `/reload`, logout or exit, so ask the user to `/reload` if the data looks stale
(check `ageSeconds`, or `date`, in the response).

If the `wow-claude-sync` MCP server is connected, prefer its tools: `get_character`, `get_quest_log`,
`quest_status`, `lookup` (quest, npc, item or object) and `list_characters`. They return the same data as
structured JSON, including `ageSeconds` for the snapshot. If two characters share a name, pass `realm` (or
`Name-Realm`). A result with `isError` says what to do next
(usually: ask the user to `/reload`, or to build the database). If it is not connected and the user wants
it, follow "Connect your agent (MCP)" in [README.md](README.md). The commands below work either way, and
raw SQL is only available through them.

| Need | Command |
| --- | --- |
| Character summary (level, zone, quest log, skills, talents, gear, bags, action bars) | `python companion/query.py me [name]` |
| Every quest in the log with giver, targets, drop rates and coordinates | `python companion/query.py quests [name]` |
| Has the character done a quest? | `python companion/query.py done "<quest name or id>" [name]` |
| Quest, NPC, item or object look-up | `python companion/query.py quest\|npc\|item\|object "<name or id>"` |
| Raw SQL (read-only) | `python companion/query.py sql "select ..."` |
| Any of the above as JSON | add `--json` (errors: `{"ok": false, "error": ...}`, exit code 1) |
| Same data over HTTP | `GET /api/character[?name=]`, `/api/characters`, `/api/quest?id=`, `/api/health` |

Character answers include `ageSeconds` (JSON and HTTP) or the age on the `Saved:` line (`me`).

Coordinates are map percentages `(x, y)`. The user can paste `/way <zone> <x> <y> <name>` into chat if they
use the TomTom add-on. The database is built from QuestieDB without its corrections, so a rare NPC position
may be off; say so when it matters.

## Working on the code

- Layout: `addon/ClaudeSync` (Lua, runs in game), `companion/` (Python; `mcp_server.py` is the MCP server), `web/index.html` (single-file
  dashboard, no build step), `scripts/` (PowerShell, and `release.py` for the release workflow), `tests/`.
- Python: standard library only, 3.10+ compatible. Run tests with `python -m unittest discover -s tests -v`.
- Lua: the add-on must never error. Wrap new snapshot sections in `try(...)` and prefer modern APIs
  (`C_SpellBook`, `C_Traits`, `C_Container`) with classic fallbacks, since clients differ. Lint with
  `luacheck addon` and run the headless tests with `lua tests/lua/run.lua` (Lua 5.1 or LuaJIT); new WoW API
  calls go in `.luacheckrc` and in the stub `tests/lua/wow_stub.lua`.
- `main` is protected: work on a branch and open a pull request; CI must pass and merges are squashed.
- Never commit Blizzard artwork (icons are fetched at run time), `config.json`, `data/`, `server.log` or anyone's SavedVariables: they are personal.
- Language: UK English in code, comments, UI text and documentation.
- Keep the server bound to `127.0.0.1`.
