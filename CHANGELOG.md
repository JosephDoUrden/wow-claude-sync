# Changelog

All notable changes are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `companion/mcp_server.py`: a read-only MCP server over stdio (standard library only) with `get_character`,
  `get_quest_log`, `quest_status`, `lookup` and `list_characters` tools, for Claude Code, Claude Desktop,
  Codex and other MCP clients. Supports MCP 2026-07-28 and, through `initialize`, 2025-11-25 back to
  2024-11-05. Set-up is in the README.
- `ageSeconds` (seconds since the game saved the snapshot) in `/api/character` and in each entry of
  `/api/characters`. The dashboard shows the age next to the sync indicator and asks for a `/reload` once the
  data is more than 30 minutes old, and `query.py me` prints it on the `Saved:` line.
- `query.py --json` for every command: one JSON document on stdout, with the same fields as the MCP tools
  (`sql` gives a list of rows, with blobs as hex). The output is plain ASCII, so it reads the same under any
  code page. Errors are `{"ok": false, "error": "..."}` with exit code 1.
- `WCS_DB_PATH` and `WCS_FLAVOUR` environment variables to point the companion at another game database or
  client folder.
- Each GitHub release has a `ClaudeSync-<version>.zip` attached: unzip it into `Interface\AddOns` to install
  the add-on by hand.

### Fixed

- Non-ASCII character, realm and item names (accents, dashes) were garbled, because the SavedVariables
  reader turned each byte of a UTF-8 escape into a separate character. They now read correctly.
- A half-written SavedVariables file (the game was still saving) can no longer crash a request: the reader
  reports it as unreadable instead. It also now accepts hex and `.5`-style numbers, long `[[...]]` strings,
  block comments, a byte-order mark and the `inf`/`nan` spellings the client can write (read as empty).
- The game database opens read-only even when its path contains `#` or `%`, and one item with malformed quest
  rewards no longer empties the rewards of every quest.
- An empty snapshot (no gear and no XP data, as the client sometimes reports when logging out from a loading
  screen or after a disconnect) no longer overwrites the last good snapshot in the session.

### Security

- A web page whose host name was made to resolve to 127.0.0.1 (DNS rebinding) could read your character data
  from the local server. The server now refuses any request whose `Host` header is not `localhost`,
  `127.0.0.1` or `[::1]`, and sends `X-Content-Type-Options: nosniff` on every response.

## [0.2.0] - 2026-12-07

### Added

- Game icons on the dashboard (action bars, talents, gear, bags and class). The add-on records icon file
  IDs; the installer downloads the ID-to-name list from wago.tools, and the server caches each image from
  Wowhead's CDN on first use. No artwork is stored in the repository.
- `/icon/<name>.jpg` endpoint and an `icons` count in `/api/health`.
- `-SkipIcons` installer option.

### Changed

- Python 3.10 or newer is required (GitHub no longer provides 3.9 runners).

## [0.1.0] - 2026-12-07

### Added

- ClaudeSync add-on: saves player, quest log, completed quests, gear, bags, skills, talents (classic and
  modern trait APIs), spells and action bars with key bindings, including stance pages.
- Companion server with dashboard and JSON API on `127.0.0.1`.
- `build_db.py`: builds a local SQLite game database from an installed QuestieDB.
- `query.py`: command-line look-ups for characters, quests, NPCs, items and objects.
- Windows installer with Task Scheduler autostart, plus start, stop and uninstall scripts.
- `AGENTS.md` so coding agents can install and use the project unattended.
