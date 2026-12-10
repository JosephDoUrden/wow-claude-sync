-- Luacheck configuration: https://luacheck.readthedocs.io
-- The add-on runs inside the WoW client (Lua 5.1). Only the game API it actually uses is declared, so a
-- typo in an API name shows up as an undefined global.

std = "lua51"
max_line_length = 120

-- Written by the add-on: the SavedVariables table and the slash command registration.
globals = {
  "ClaudeSyncDB",
  "SLASH_CLAUDESYNC1",
  "SlashCmdList",
}

read_globals = {
  -- Lua extensions in the WoW client
  "date",
  "time",

  -- Constants and enums
  "BOOKTYPE_SPELL",
  "Enum",

  -- Namespaced APIs
  "C_AddOns",
  "C_ClassTalents",
  "C_Container",
  "C_Item",
  "C_Map",
  "C_QuestLog",
  "C_Spell",
  "C_SpellBook",
  "C_Timer",
  "C_Traits",

  -- Frames
  "CreateFrame",

  -- Add-on metadata (classic clients have only the global)
  "GetAddOnMetadata",

  -- Unit and character
  "GetMoney",
  "GetRealmName",
  "GetSubZoneText",
  "GetXPExhaustion",
  "GetZoneText",
  "UnitCharacterPoints",
  "UnitClass",
  "UnitHealthMax",
  "UnitLevel",
  "UnitName",
  "UnitRace",
  "UnitXP",
  "UnitXPMax",

  -- Quests
  "GetNumQuestLeaderBoards",
  "GetNumQuestLogEntries",
  "GetQuestLogLeaderBoard",
  "GetQuestLogTitle",
  "GetQuestsCompleted",
  "QueryQuestsCompleted",

  -- Items, gear and bags
  "GetContainerItemInfo",
  "GetContainerItemLink",
  "GetContainerNumSlots",
  "GetInventoryItemLink",
  "GetItemIcon",
  "GetItemInfo",

  -- Skills and professions
  "GetNumSkillLines",
  "GetProfessionInfo",
  "GetProfessions",
  "GetSkillLineInfo",

  -- Talents
  "GetNumTalentTabs",
  "GetNumTalents",
  "GetTalentInfo",
  "GetTalentTabInfo",

  -- Spells
  "GetNumSpellTabs",
  "GetSpellBookItemName",
  "GetSpellBookItemTexture",
  "GetSpellInfo",
  "GetSpellTabInfo",
  "GetSpellTexture",

  -- Action bars
  "GetActionInfo",
  "GetActionTexture",
  "GetBindingKey",
  "GetMacroInfo",
  "HasAction",
}
