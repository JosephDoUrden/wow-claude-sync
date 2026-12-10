# wow-claude-sync

Give your AI assistant (Claude, Codex or any coding agent) live context about your World of Warcraft
character, and get a local dashboard of your quest log with quest givers, targets, drop rates and map
coordinates.

- **ClaudeSync add-on**: saves your level, position, quest log, completed quests, gear, bags, professions,
  talents, spells and action-bar key bindings each time you `/reload` or log out. It only reads game state;
  it automates nothing.
- **Companion server**: a small Python program (standard library only) that reads that file, enriches it
  from a game database built locally from your installed QuestieDB, and serves a dashboard and JSON API on
  `http://localhost:8137`, visible only to your own computer.
- **Agent instructions** ([AGENTS.md](AGENTS.md)): tell Claude Code, Codex and similar tools how to install
  everything and how to answer questions about your character from real data.

Tested with **WoW Forever** on Windows. Other Classic-style clients may work with small changes.

> Not affiliated with Anthropic, OpenAI or Blizzard Entertainment.

## Install

### Let your agent do it

Clone the repository, open it in Claude Code or Codex, and say:

> Install this repo.

The agent follows [AGENTS.md](AGENTS.md): it checks Python and your game folder, runs the installer,
verifies it and tells you the one thing it cannot do for you (restarting the game).

### Do it yourself

Requirements: Windows 10 or 11, [Python 3.10+](https://www.python.org/downloads/), World of Warcraft, and
ideally the [Questie](https://github.com/Questie/Questie) add-on (it provides the quest database).

```powershell
git clone https://github.com/JosephDoUrden/wow-claude-sync.git
cd wow-claude-sync
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\install.ps1
```

Or double-click `install.cmd`.

Then **fully restart the game**, tick **Claude Sync** in the AddOns list, log in and type `/reload`.
The dashboard at <http://localhost:8137> updates within five seconds of every `/reload`.

The installer:

1. finds Python and your `World of Warcraft\_forever_` folder (on any drive);
2. writes `config.json`;
3. copies the add-on into `Interface\AddOns`;
4. builds `data\wow.sqlite` from your QuestieDB (about a minute, around 20 MB);
5. downloads the list of game icons (file ID to icon name) from [wago.tools](https://wago.tools);
6. registers a Task Scheduler task, **ClaudeSyncCompanion**, that starts the server at log-on with no window
   and restarts it if it crashes;
7. checks that the server answers.

| Option | Purpose |
| --- | --- |
| `-WowPath "D:\Games\World of Warcraft"` | Game folder, if it is not found automatically |
| `-Flavour _classic_era_` | Another client folder (untested) |
| `-Port 8140` | Another port |
| `-NoAutostart` | Do not register the task; run `python companion\server.py` yourself |
| `-SkipDatabase` | Skip building the quest database |
| `-SkipIcons` | Skip the icon list (the dashboard then shows no icons) |

Run it again at any time (for example after `git pull`) to update.

## Use

**In game**

- `/reload`: saves your data to disk (the game writes add-on data only on reload, logout or exit).
- `/claude`: takes a snapshot and prints a one-line summary and any errors.

**Dashboard**: <http://localhost:8137>. It shows your quest log sorted by what to do next, with
location buttons that copy a TomTom `/way` command, plus action bars, talents, skills, gear and bags. If you
play several characters, pick one from the menu.

**From the command line (or your agent)**

```powershell
python companion\query.py me                      # character summary
python companion\query.py quests                  # quest log with givers, targets and coordinates
python companion\query.py done "The Demon Seed"   # completed, in the log, or not done
python companion\query.py npc "Rawrk"             # where an NPC is and what quests it has
python companion\query.py item "Linen Cloth"      # who drops or sells an item
python companion\query.py quests --json           # the same, as one JSON document
```

`me` says how long ago the game saved the data. Add `--json` anywhere after the command for one JSON document
on stdout instead of text, with the same fields as the MCP tools below (`sql` gives a list of row objects,
with blobs as hex). The JSON is plain ASCII (`Zoë` is written `Zoë`). On an error it prints `{"ok": false, "error": "..."}` and exits with code 1.

The dashboard's status line also shows the age of the data, and asks you to `/reload` once it is more than
30 minutes old.

**API** (all `GET`, JSON):

| Endpoint | Returns |
| --- | --- |
| `/api/health` | Server version, database status, number of characters |
| `/api/characters` | Characters with data, newest first, each with `ageSeconds` |
| `/api/character?name=&realm=` | One character (default: last saved) with `ageSeconds`, the seconds since the game saved it; add `full=1` for completed quest IDs |
| `/api/quest?id=` | Quest details from the game database |

**Manage the server**: `scripts\start.ps1`, `scripts\stop.ps1`, and `scripts\uninstall.ps1`
(`-RemoveAddon` and `-RemoveData` remove the add-on and local data as well). Logs go to `server.log`.

## Connect your agent (MCP)

`companion\mcp_server.py` is an [MCP](https://modelcontextprotocol.io) server over stdio, so Claude Code,
Claude Desktop, Codex and other MCP clients can query your character through typed tools instead of running
`query.py`. It is read-only, uses only the Python standard library, and does not need the dashboard server.
The client starts it on demand; there is nothing to keep running.

| Tool | Returns |
| --- | --- |
| `get_character` | Level, XP, gold, zone and position, skills, talents, gear, bags, action bars, snapshot age |
| `get_quest_log` | Every quest in the log with objectives, giver, turn-in, targets, drop rates, coordinates, rewards |
| `quest_status` | Completed, in the quest log or not done, by quest name or ID |
| `lookup` | A quest, NPC, item or object from the game database |
| `list_characters` | Characters with data, newest first |

The examples assume the repository is in `C:\Users\you\wow-claude-sync`; change the path to yours. If
`python` is not on your `PATH` (or opens the Microsoft Store), use the full path printed by
`py -3 -c "import sys; print(sys.executable)"` instead.

**Claude Code** (PowerShell; `--scope user` makes it available in every project):

```powershell
claude mcp add --transport stdio --scope user wow-claude-sync -- python C:\Users\you\wow-claude-sync\companion\mcp_server.py
```

Or share it with a project through `.mcp.json` in the project root:

```json
{
  "mcpServers": {
    "wow-claude-sync": {
      "type": "stdio",
      "command": "python",
      "args": ["C:\\Users\\you\\wow-claude-sync\\companion\\mcp_server.py"]
    }
  }
}
```

Check it with `claude mcp get wow-claude-sync`, or `/mcp` inside Claude Code.

**Claude Desktop**: Settings, Developer, Edit Config opens `%APPDATA%\Claude\claude_desktop_config.json`.
Add the server, save, then quit and restart Claude Desktop:

```json
{
  "mcpServers": {
    "wow-claude-sync": {
      "command": "python",
      "args": ["C:\\Users\\you\\wow-claude-sync\\companion\\mcp_server.py"]
    }
  }
}
```

Its stderr goes to `%APPDATA%\Claude\logs\mcp-server-wow-claude-sync.log`.

**Codex** (CLI, IDE extension and desktop app share the same configuration):

```powershell
codex mcp add wow-claude-sync -- python C:\Users\you\wow-claude-sync\companion\mcp_server.py
```

Or add this to `~\.codex\config.toml` (or a trusted project's `.codex\config.toml`):

```toml
[mcp_servers.wow-claude-sync]
command = "python"
args = ['C:\Users\you\wow-claude-sync\companion\mcp_server.py']
```

The character tools take an optional `name` and `realm` (or `Name-Realm` in `name`); the realm is needed only
when two characters share a name.

The server reads the same `config.json` as the rest of the companion. Environment variables override it, for
example in the client's `env` setting: `WCS_WOW_PATH` (game folder), `WCS_FLAVOUR` (client folder such as
`_forever_`) and `WCS_DB_PATH` (game database, default `data\wow.sqlite`). Character data is only as fresh as your last `/reload`; the tools report its age
so the agent can ask you to reload.

It speaks MCP revision 2026-07-28 (stateless requests and `server/discover`) and, through the `initialize`
handshake, 2025-11-25, 2025-06-18, 2025-03-26 and 2024-11-05.

## Privacy

Your character data stays on your computer. The server listens on `127.0.0.1` only and nothing about your
character is uploaded anywhere. It also refuses requests addressed to any host name other than `localhost`,
`127.0.0.1` or `[::1]`, so a web page cannot reach it by pointing its own domain at your computer. The only outgoing requests are for icons: the installer downloads the public
icon list from wago.tools, and the server fetches each icon image from Wowhead's CDN by its name the first
time it is shown, then caches it in `data\icon-cache`. Your browser talks only to the local server. Your assistant sees your character data only when it reads
it with the commands above. `config.json`, `data/` and `server.log` are ignored by Git.

[docs/what-the-addon-reads.md](docs/what-the-addon-reads.md) lists every game API the add-on calls, what it
saves and what it never does.

## How it works

```
WoW client --(/reload)--> WTF\...\SavedVariables\ClaudeSync.lua
                                   |
QuestieDB (installed) --build_db--> data\wow.sqlite
                                   |
               companion\server.py (127.0.0.1:8137) --> dashboard, JSON API
               companion\query.py                   --> your terminal or agent
```

Add-ons cannot open network connections, so the SavedVariables file is the only way data leaves the game.
QuestieDB stores its database inside its `.toc` file as base64-encoded CBOR; `companion/build_db.py`
decodes it into SQLite. Icons: the add-on records each icon's file ID, `companion/icons.py` maps IDs to names,
and `/icon/<name>.jpg` serves the cached image. No Blizzard artwork is stored in this repository. QuestieDB's correction files are not applied, so a few positions may be off.

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Planned work is in
[ROADMAP.md](ROADMAP.md). Report security problems
privately as described in [SECURITY.md](SECURITY.md).

## Licence

[MIT](LICENSE). The quest database is generated on your machine from your own copy of QuestieDB
(GPL-3.0) and is not distributed with this project. Icons are fetched on demand and are not distributed
either. World of Warcraft is a trademark of Blizzard
Entertainment.
