# Roadmap

Where the project is going and in what order. Each milestone names the outcome first and the work second.
Items move to [CHANGELOG.md](CHANGELOG.md) when they ship. Last updated 10 Dec 2026.

The order can change. If you want something that is not here, open an issue.

## Where this fits

[wow-mcp](https://github.com/Piekario/wow-mcp) covers similar ground with a Go server and a much larger set
of MCP tools. This project keeps a different shape: one Python process with no packages to install, a
dashboard you can read without an agent, and a local database of every quest, NPC and item, so it can answer
questions about quests you have not picked up yet. The roadmap leans on those three things and does not try
to match tool counts.

## What stays fixed

- The add-on only reads game state. It never automates play, sends chat or clicks for you.
- Character data stays on your computer. The server listens on `127.0.0.1` only.
- The companion uses the Python standard library and nothing else.
- No Blizzard artwork and no QuestieDB data in the repository.
- Free, with no paid tier.

## 0.3.0: an agent can use it without reading the manual

Today an agent has to learn the command-line tool from `AGENTS.md`. After this release it connects once
and gets typed tools.

- [ ] **MCP server** over stdio (`companion/mcp_server.py`): character summary, quest log, quest status
      and quest, NPC, item and object look-ups as five tools, with set-up snippets for Claude Code, Claude
      Desktop and Codex.
- [ ] **Reject requests with a foreign `Host` header.** A web page can use DNS rebinding to reach a
      server on `127.0.0.1`; checking the header closes that.
- [ ] **Data age in every answer** (`ageSeconds`), so an agent knows when to ask for a `/reload`.
- [ ] `query.py --json` for scripts.
- [ ] **Lua checks in CI**: `luacheck` with the WoW globals, and a headless run of the snapshot code
      against a stubbed game API on Lua 5.1.
- [ ] **Parser regression tests** for the Lua literals other SavedVariables parsers have got wrong: hex and
      exponent numbers, `.5`, long strings, `--` inside strings, sparse and zero-based integer keys.
- [ ] **A list of every game API the add-on calls**, and what it will never do, in `docs/`.
- [ ] **One version number.** It lives in three files today; a test should fail when they disagree.
- [ ] **Release workflow**: a tag builds `ClaudeSync-<version>.zip` and attaches it to a GitHub release.

## 0.4.0: answers, not dumps

The snapshot says what you have. This release works out what to do with it.

- [ ] `available`: quests you can pick up now (level, race, class and prerequisites met, not yet done),
      nearest first.
- [ ] `next`: a short ordered plan covering turn-ins, objectives close to you and quests to pick up on
      the way.
- [ ] **Snapshot history**: the server keeps earlier snapshots, so "what changed since yesterday" has an
      answer (levels, gold, quests finished, gear swapped).
- [ ] **More of the character**: reputation, currencies, bank (when opened), pet, known flight paths,
      profession recipes, buffs, guild and group.
- [ ] **Apply QuestieDB corrections**, so NPC positions match what Questie shows in game.
- [ ] Exact spawn points next to the zone average the database returns today.

## 0.5.0: runs where you play

- [ ] **Python installer for every platform**: macOS (launchd), Linux (systemd user unit, Wine and Proton
      paths), Windows (Task Scheduler). `install.ps1` becomes a thin wrapper.
- [ ] **More clients**: Classic Era, Anniversary, the current progression Classic and retail, each tested
      and listed in a support table.
- [ ] **Add-on sites**: CurseForge, Wago and WoWInterface uploads from the release workflow.
- [ ] Several accounts and several game folders in one dashboard.

## 1.0.0: safe to build on

- [ ] A documented, versioned snapshot schema with a compatibility promise.
- [ ] Stable API and MCP tool names.
- [ ] A snapshot fixture for each supported client, used by the tests.

## Not planned

- Anything that plays the game for you.
- A hosted service, accounts or telemetry.
- Third-party Python packages.
