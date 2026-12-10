# What the add-on reads and writes

This page describes what the ClaudeSync add-on does inside the game. It is for players deciding whether to
install it and for anyone auditing it. Every statement here comes from
[`addon/ClaudeSync/ClaudeSync.lua`](../addon/ClaudeSync/ClaudeSync.lua), a single file of plain Lua. Last
checked against the code on 10 Dec 2026.

The add-on reads your character's state through the game's own add-on API. It puts what it reads into one
table, `ClaudeSyncDB`, which the `.toc` declares as a per-character SavedVariable. The game, not the add-on,
writes that table to disk when you `/reload`, log out or exit.

A test (`tests/test_docs.py`) checks this page against `.luacheckrc`, which lists every game global the
add-on reads. If the code starts calling a new game API, the test fails until it is listed here.

## When it runs

The add-on creates one frame with `CreateFrame` and uses it only to receive game events. The frame has no
size, text or textures, so nothing appears on screen.

| Event | What happens |
| --- | --- |
| `PLAYER_ENTERING_WORLD` | After 5 seconds, a snapshot is taken (reason `login`). Then, if the client has `QueryQuestsCompleted`, it is called once inside `pcall`. On clients that have it, this asks the game for the list of completed quests so that a later snapshot can read it. The event fires after every loading screen, not only at log-in. |
| `QUEST_LOG_UPDATE` | Debounced snapshot (see below). |
| `PLAYER_LEVEL_UP` | Debounced snapshot. |
| `SKILL_LINES_CHANGED` | Debounced snapshot. |
| `CHARACTER_POINTS_CHANGED` | Debounced snapshot. |
| `PLAYER_EQUIPMENT_CHANGED` | Debounced snapshot. |
| `PLAYER_LOGOUT` | A snapshot is taken at once (reason `logout`). |

Debounce: the first of these events starts a 2-second timer. Further events in those 2 seconds are ignored.
When the timer ends, one snapshot is taken, with the name of the first event as its reason. Both delays use
`C_Timer.After`. There are no other timers and no per-frame (`OnUpdate`) code.

The add-on also registers one slash command, `/claude`, by setting `SLASH_CLAUDESYNC1` and
`SlashCmdList.CLAUDESYNC`. Typing it takes a snapshot at once (reason `slash`) and prints one line to your
own chat window:

```
Claude Sync: <name> level <level>: <n> quests in log, <n> completed. Type /reload to write it to disk.
```

If any part of the snapshot failed, it prints a second line starting `Errors:` with the error messages.

## What it reads

A snapshot has the sections below. Each section runs inside `pcall`, so an error in one section is recorded
in `errors` and the others still run. Where clients differ, the add-on uses the modern API if it exists and
falls back to the classic one. Every unit query asks about `"player"`, which is you.

| Section | Game API called | What is saved |
| --- | --- | --- |
| Version metadata | `C_AddOns.GetAddOnMetadata`, classic `GetAddOnMetadata`; `time`; `date` | `version` (always 1), `addonVersion` (from the `.toc`), `reason`, `time`, `date` (local time as text) |
| Player | `UnitName`, `GetRealmName`, `UnitRace`, `UnitClass`, `UnitLevel`, `UnitXP`, `UnitXPMax`, `GetXPExhaustion`, `GetMoney`, `UnitHealthMax`, `GetZoneText`, `GetSubZoneText`, `C_Map.GetBestMapForUnit`, `C_Map.GetPlayerMapPosition` | Name, realm, race and class (the game's internal tokens), level, XP and XP to next level, rested XP, money in copper, maximum health, zone and subzone names, map ID, and your x and y position on that map as percentages |
| Quests | `C_QuestLog.GetNumQuestLogEntries`, `C_QuestLog.GetInfo`; classic `GetNumQuestLogEntries`, `GetQuestLogTitle`, `GetNumQuestLeaderBoards`, `GetQuestLogLeaderBoard` | For each quest in your log: ID, title, level, the header it sits under, complete or failed, suggested group size, and (classic only) each objective's text, type and whether it is done |
| Completed | `C_QuestLog.GetAllCompletedQuestIDs`; classic `GetQuestsCompleted` | A sorted list of the IDs of quests this character has completed |
| Gear | `GetInventoryItemLink` | For equipment slots 1 to 19: slot name, item ID, item name and icon |
| Bags | `C_Container.GetContainerNumSlots`, `C_Container.GetContainerItemInfo`; classic `GetContainerNumSlots`, `GetContainerItemInfo`, `GetContainerItemLink` | Items in your backpack and four bags (bag IDs 0 to 4, not the bank), merged by item ID: ID, name, icon and total count |
| Skills | `GetNumSkillLines`, `GetSkillLineInfo`; otherwise `GetProfessions`, `GetProfessionInfo` | Each skill or profession: name, category, rank and maximum rank |
| Talents | `C_ClassTalents.GetActiveConfigID`, `C_Traits.GenerateImportString`, `C_Traits.GetConfigInfo`, `C_Traits.GetTreeCurrencyInfo`, `C_Traits.GetTreeNodes`, `C_Traits.GetNodeInfo`, `C_Traits.GetEntryInfo`, `C_Traits.GetDefinitionInfo`; classic `GetNumTalentTabs`, `GetTalentTabInfo`, `GetNumTalents`, `GetTalentInfo`, `UnitCharacterPoints` | Classic: each talent tab with its name, points spent, and every talent's name, tier, column, rank, maximum rank and icon, plus unspent points. Modern: the loadout import string, and each tree's chosen nodes (spell ID, name, rank, maximum rank, icon, position), plus unspent points |
| Spells | `C_SpellBook.GetNumSpellBookSkillLines`, `C_SpellBook.GetSpellBookSkillLineInfo`, `C_SpellBook.GetSpellBookItemInfo`, `Enum.SpellBookSpellBank.Player`, `Enum.SpellBookItemType.Spell`; classic `GetNumSpellTabs`, `GetSpellTabInfo`, `GetSpellBookItemName`, `GetSpellBookItemTexture`, `BOOKTYPE_SPELL` | Each spell in your own spellbook (guild spell lines are skipped): tab, name, rank, spell ID (modern only) and icon |
| Actions | `GetBindingKey`, `HasAction`, `GetActionInfo`, `GetActionTexture`, `GetMacroInfo` | For each of action slots 1 to 120 that holds something: slot, type (spell, item, macro and so on), ID, name, icon and the key bound to it. For a macro, only its name is kept, not its text |
| Names and icons (used by the sections above) | `C_Item.GetItemIconByID`, `C_Item.GetItemNameByID`, `C_Spell.GetSpellTexture`, `C_Spell.GetSpellName`; classic `GetItemIcon`, `GetItemInfo`, `GetSpellTexture`, `GetSpellInfo` | Item and spell names, and icons as file IDs (or texture paths on older clients) |

Two values come from objects the APIs above return, not from globals: the map position object's `GetXY`,
and the item ID and name, which are cut out of the item link text.

## What it writes

- **The `ClaudeSyncDB` table.** Each snapshot replaces the whole table. It holds the sections above plus
  `errors`, a list of messages from any section that failed. One exception: if a snapshot looks empty (no
  XP total and no gear), which can happen while the client is shutting down, and the previous table had gear,
  the previous table is kept. The game saves the table to
  `WTF\Account\<account>\<realm>\<character>\SavedVariables\ClaudeSync.lua` on `/reload`, logout or exit.
- **The `/claude` chat line**, and the `Errors:` line when there are errors. Both are printed to your own
  chat window with `print` and are not sent to anyone.

Apart from registering `/claude`, the add-on writes nothing else: no other globals, no settings, no files.

## What it never does

Each point below can be checked by searching `ClaudeSync.lua`.

- It sends no chat, whisper, channel or add-on messages. There is no `SendChatMessage` or
  `SendAddonMessage` in the file.
- It does not target, cast, use items, move your character, click buttons, or create or edit macros. It
  reads action slots and key bindings but never sets them.
- It does not hook or change other add-ons or the default interface. There is no `hooksecurefunc`, no
  `HookScript` and no reassignment of any game function.
- It calls no protected functions. Apart from the read-only queries listed above, the only game
  functions it calls are `C_Timer.After`, `CreateFrame` and `print`.
- It opens no network connections. Add-on code has no API for that; the SavedVariables file is the only way
  the data leaves the game.
- It reads nothing about other players. Every unit query passes `"player"`. The other calls return your
  own character's bags, spellbook, talents, action bars and quests, or the realm and zone you are in.
- It uses no timers other than the two listed in [When it runs](#when-it-runs).

## Policy note

This page is the project's own description of the add-on. It is not an approval from Blizzard and it is not
legal advice. Blizzard's rules for add-ons are in the
[UI Add-On Development Policy](https://us.forums.blizzard.com/en/wow/t/ui-add-on-development-policy/24534).
In relation to that policy's plain points: the add-on is free and MIT-licensed, its source is the readable
Lua file shown in this repository with no build step, and the only text it shows in game is the `/claude`
summary, with no advertising or requests for donations.
