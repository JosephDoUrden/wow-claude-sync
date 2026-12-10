-- A minimal stand-in for the WoW client API, enough to load ClaudeSync.lua and take a snapshot.
-- Two profiles: "classic" (global functions, as on Classic Era) and "modern" (C_* namespaces).
-- Every character, item and quest below is made up.

local M = {}

local NOW = 1765000000

local function itemLink(id, name)
  return "|cffffffff|Hitem:" .. id .. "::::::::23:::::|h[" .. name .. "]|h|r"
end

-- Data shared by both profiles. Tests may change `state` before a snapshot.
local function newState()
  return {
    player = {
      name = "Testchar", realm = "Testrealm", race = "Dwarf", class = "HUNTER", level = 23,
      xp = 4100, xpMax = 13000, rested = nil, money = 123456, hp = 812,
      zone = "Wetlands", subzone = "Harbour Docks", mapID = 1437, px = 0.10456, py = 0.60123,
    },
    -- Quest log rows, in order. `complete` uses the classic encoding (1, -1 or nil).
    questLog = {
      { header = true, title = "Wetlands" },
      { id = 101, title = "Lost Crate", level = 22, group = 0, complete = 1,
        obj = { { "Crate recovered: 1/1", "item", true } } },
      { id = 102, title = "Trouble at the Shore", level = 23, group = 0,
        obj = { { "Shore crawler slain: 4/10", "monster", false }, { "Glinting scale: 2/5", "item", nil } } },
      { header = true, title = "Loch Modan" },
      { id = 103, title = "Escort Gone Wrong", level = 20, group = 3, complete = -1, obj = {} },
    },
    completed = { 300, 5, 42 },
    gear = {
      [1] = { 9101, "Test Helm" },
      [5] = { 9105, "Test Tunic" },
      [16] = { 9116, "Test Axe" },
      [18] = { 9118, "Test Rifle" },
      [19] = { 9119, "Test Tabard" },
    },
    -- bags[bag][slot] = { itemID, name, count }
    bags = {
      [0] = { size = 4, [1] = { 9001, "Rough Cloth", 5 }, [2] = { 9001, "Rough Cloth", 3 },
              [3] = { 9002, "Minor Tonic", 1 }, [4] = { 9003, "Odd Pebble", nil } },
      [1] = { size = 2, [1] = { 9001, "Rough Cloth", 2 } },
    },
    -- Action slots: slot = { type, id }
    actions = {
      [1] = { "spell", 75 },
      [2] = { "item", 9002 },
      [61] = { "macro", 5 },
      [73] = { "spell", 1494 },
      [74] = { "spell", 75 },
      [75] = { "spell", 3044 },
    },
    bindings = { ACTIONBUTTON1 = "1", ACTIONBUTTON2 = "2", MULTIACTIONBAR1BUTTON1 = "SHIFT-1" },
    spellNames = { [75] = "Auto Shot", [1494] = "Track Beasts", [3044] = "Arcane Shot", [6603] = "Attack",
                   [19434] = "Aimed Shot" },
    itemNames = { [9002] = "Minor Tonic" },
    macros = { [5] = "Pet attack" },
    -- .toc fields per add-on name, as GetAddOnMetadata returns them
    metadata = { ClaudeSync = { Version = "9.8.7-stub" } },
  }
end

local function addonMetadata(state)
  return function(name, field)
    local m = state.metadata[name]
    return m and m[field] or nil
  end
end

local function common(env, state, h)
  env.time = function() return NOW end
  env.date = function(fmt) return os.date(fmt, NOW) end
  env.print = function(...)
    local parts = {}
    for i = 1, select("#", ...) do parts[i] = tostring((select(i, ...))) end
    h.printed[#h.printed + 1] = table.concat(parts, " ")
  end

  env.CreateFrame = function(kind)
    local frame = { kind = kind, events = {}, scripts = {} }
    function frame:RegisterEvent(e) self.events[#self.events + 1] = e end
    function frame:SetScript(name, fn) self.scripts[name] = fn end
    h.frames[#h.frames + 1] = frame
    return frame
  end
  env.C_Timer = {
    After = function(delay, fn) h.timers[#h.timers + 1] = { delay = delay, fn = fn } end,
  }
  env.SlashCmdList = {}

  env.UnitName = function() return state.player.name end
  env.GetRealmName = function() return state.player.realm end
  env.UnitRace = function() return state.player.race, state.player.race end
  env.UnitClass = function() return "Hunter", state.player.class end
  env.UnitLevel = function() return state.player.level end
  env.UnitXP = function() return state.player.xp end
  env.UnitXPMax = function() return state.player.xpMax end
  env.GetXPExhaustion = function() return state.player.rested end
  env.GetMoney = function() return state.player.money end
  env.UnitHealthMax = function() return state.player.hp end
  env.GetZoneText = function() return state.player.zone end
  env.GetSubZoneText = function() return state.player.subzone end
  env.C_Map = {
    GetBestMapForUnit = function() return state.player.mapID end,
    GetPlayerMapPosition = function()
      return { GetXY = function() return state.player.px, state.player.py end }
    end,
  }

  env.GetNumQuestLeaderBoards = function(i)
    local row = state.questLog[i]
    return row and row.obj and #row.obj or 0
  end
  env.GetQuestLogLeaderBoard = function(j, i)
    local o = state.questLog[i].obj[j]
    return o[1], o[2], o[3]
  end

  env.GetInventoryItemLink = function(_, slot)
    local g = state.gear[slot]
    return g and itemLink(g[1], g[2]) or nil
  end

  env.GetBindingKey = function(command) return state.bindings[command] end
  env.HasAction = function(slot) return state.actions[slot] ~= nil end
  env.GetActionInfo = function(slot)
    local a = state.actions[slot]
    return a[1], a[2]
  end
  env.GetMacroInfo = function(id) return state.macros[id] end
  env.GetActionTexture = function(slot) return 100000 + slot end
end

local function classic(env, state, h)
  env.GetAddOnMetadata = addonMetadata(state)
  env.GetNumQuestLogEntries = function() return #state.questLog, 3 end
  env.GetQuestLogTitle = function(i)
    local r = state.questLog[i]
    if not r then return nil end
    if r.header then return r.title, 0, nil, true, false, nil, nil, 0 end
    return r.title, r.level, r.group, false, false, r.complete, 1, r.id
  end
  env.GetQuestsCompleted = function()
    local t = {}
    for _, id in ipairs(state.completed) do t[id] = true end
    return t
  end
  env.QueryQuestsCompleted = function() h.queried = (h.queried or 0) + 1 end

  env.GetContainerNumSlots = function(bag) return state.bags[bag] and state.bags[bag].size or 0 end
  env.GetContainerItemLink = function(bag, slot)
    local it = state.bags[bag] and state.bags[bag][slot]
    return it and itemLink(it[1], it[2]) or nil
  end
  env.GetContainerItemInfo = function(bag, slot)
    local it = state.bags[bag] and state.bags[bag][slot]
    if not it then return nil end
    return 7000 + it[1], it[3]
  end
  env.GetItemIcon = function(id) return 8000 + id end
  env.GetItemInfo = function(id) return state.itemNames[id] end
  env.GetSpellInfo = function(id) return state.spellNames[id], nil, 6000 + id end
  env.GetSpellTexture = function(id) return 6000 + id end

  local skills = {
    { "Professions", true }, { "Mining", false, 75, 150 },
    { "Weapon Skills", true }, { "Guns", false, 110, 115 }, { "Axes", false, 1, 115 },
  }
  env.GetNumSkillLines = function() return #skills end
  env.GetSkillLineInfo = function(i)
    local s = skills[i]
    return s[1], s[2], true, s[3] or 0, 0, 0, s[4] or 0
  end

  local talents = {
    { name = "Beast Mastery", { "Improved Aspect", 1001, 1, 2, 3, 5 }, { "Endurance Training", 1002, 1, 3, 2, 5 } },
    { name = "Marksmanship", { "Lethal Shots", 2001, 1, 2, 0, 5 }, false },
  }
  env.GetNumTalentTabs = function() return #talents end
  env.GetTalentTabInfo = function(t) return talents[t].name, 500 + t, 0, "Hunter" .. t end
  env.GetNumTalents = function(t) return #talents[t] end
  env.GetTalentInfo = function(t, i)
    local x = talents[t][i]
    if not x then return nil end
    return x[1], x[2], x[3], x[4], x[5], x[6]
  end
  env.UnitCharacterPoints = function() return 9 end

  env.BOOKTYPE_SPELL = "spell"
  local tabs = { { "General", 0, 2 }, { "Marksmanship", 2, 1 } }
  local book = { { "Attack", "" }, { "Auto Shot", "" }, { "Arcane Shot", "Rank 2" } }
  env.GetNumSpellTabs = function() return #tabs end
  env.GetSpellTabInfo = function(t) return tabs[t][1], 3000, tabs[t][2], tabs[t][3] end
  env.GetSpellBookItemName = function(i, bookType)
    h.bookTypes[#h.bookTypes + 1] = bookType
    return book[i][1], book[i][2]
  end
  env.GetSpellBookItemTexture = function(i) return 3000 + i end
end

local function modern(env, state, h)
  env.C_AddOns = { GetAddOnMetadata = addonMetadata(state) }
  env.Enum = { SpellBookSpellBank = { Player = 0 }, SpellBookItemType = { Spell = 1, Flyout = 2 } }

  env.C_QuestLog = {
    GetNumQuestLogEntries = function() return #state.questLog, 3 end,
    GetInfo = function(i)
      local r = state.questLog[i]
      if not r then return nil end
      if r.header then return { title = r.title, isHeader = true } end
      return { title = r.title, level = r.level, isHeader = false, isComplete = r.complete == 1,
               questID = r.id, suggestedGroup = r.group }
    end,
    GetAllCompletedQuestIDs = function()
      local t = {}
      for i, id in ipairs(state.completed) do t[i] = id end
      return t
    end,
  }

  env.C_Container = {
    GetContainerNumSlots = function(bag) return state.bags[bag] and state.bags[bag].size or 0 end,
    GetContainerItemInfo = function(bag, slot)
      local it = state.bags[bag] and state.bags[bag][slot]
      if not it then return nil end
      return { hyperlink = itemLink(it[1], it[2]), stackCount = it[3], iconFileID = 7000 + it[1] }
    end,
  }
  env.C_Item = {
    GetItemIconByID = function(id) return 8000 + id end,
    GetItemNameByID = function(id) return state.itemNames[id] end,
  }
  env.C_Spell = {
    GetSpellName = function(id) return state.spellNames[id] end,
    GetSpellTexture = function(id) return 6000 + id end,
  }

  local profs = { [1] = { "Mining", 75, 150 }, [4] = { "Fishing", 30, 75 }, [5] = { "Cooking", 60, 75 } }
  env.GetProfessions = function() return 1, nil, nil, 4, 5 end
  env.GetProfessionInfo = function(i)
    local p = profs[i]
    return p[1], 4000 + i, p[2], p[3]
  end

  local nodes = {
    [11] = { activeRank = 2, maxRanks = 2, activeEntry = { entryID = 901 }, posX = 100, posY = 200 },
    [12] = { activeRank = 0, maxRanks = 1, activeEntry = { entryID = 902 }, posX = 300, posY = 200 },
    [13] = { activeRank = 1, maxRanks = 1, activeEntry = { entryID = 903 }, posX = 100, posY = 400 },
  }
  local entries = { [901] = { definitionID = 7001 }, [902] = { definitionID = 7002 }, [903] = { definitionID = 7003 } }
  local defs = { [7001] = { spellID = 19434 }, [7002] = { spellID = 75 }, [7003] = { overrideName = "Steady Hands" } }
  env.C_ClassTalents = { GetActiveConfigID = function() return 77 end }
  env.C_Traits = {
    GenerateImportString = function(cfg) return "LOADOUT-" .. cfg end,
    GetConfigInfo = function() return { treeIDs = { 500 } } end,
    GetTreeCurrencyInfo = function() return { { quantity = 2 }, { quantity = 1 } } end,
    GetTreeNodes = function() return { 11, 12, 13 } end,
    GetNodeInfo = function(_, nid) return nodes[nid] end,
    GetEntryInfo = function(_, eid) return entries[eid] end,
    GetDefinitionInfo = function(did) return defs[did] end,
  }

  local lines = {
    { name = "General", itemIndexOffset = 0, numSpellBookItems = 2 },
    { name = "Guild", isGuild = true, itemIndexOffset = 2, numSpellBookItems = 1 },
    { name = "Marksmanship", itemIndexOffset = 3, numSpellBookItems = 2 },
  }
  local items = {
    { itemType = 1, name = "Attack", subName = "", spellID = 6603, iconID = 4601 },
    { itemType = 2, name = "Some Flyout", spellID = 1 },
    { itemType = 1, name = "Guild Perk", spellID = 2 },
    { itemType = 1, name = "Arcane Shot", subName = "Rank 2", spellID = 3044 },
    { itemType = 1, name = "Aimed Shot", spellID = 19434, iconID = 4602 },
  }
  env.C_SpellBook = {
    GetNumSpellBookSkillLines = function() return #lines end,
    GetSpellBookSkillLineInfo = function(l) return lines[l] end,
    GetSpellBookItemInfo = function(i, bank)
      h.banks[#h.banks + 1] = bank
      return items[i]
    end,
  }
end

-- Returns a harness: `env` is the add-on's global table, `state` the character data, plus helpers.
function M.new(profile)
  local state = newState()
  local h = { state = state, printed = {}, frames = {}, timers = {}, bookTypes = {}, banks = {} }
  local env = setmetatable({}, { __index = _G })
  common(env, state, h)
  if profile == "classic" then classic(env, state, h)
  elseif profile == "modern" then modern(env, state, h)
  else error("unknown profile " .. tostring(profile)) end
  h.env = env

  function h.load(path)
    local chunk, err
    if setfenv then
      chunk, err = loadfile(path)
      if chunk then setfenv(chunk, env) end
    else
      chunk, err = loadfile(path, "t", env)
    end
    assert(chunk, err)
    -- The client calls each add-on file with the add-on's name and its private table.
    chunk("ClaudeSync", {})
    h.frame = h.frames[1]
  end

  function h.fire(event, ...)
    h.frame.scripts.OnEvent(h.frame, event, ...)
  end

  function h.runTimers()
    local due = h.timers
    h.timers = {}
    for _, t in ipairs(due) do t.fn() end
  end

  function h.slash(msg)
    env.SlashCmdList.CLAUDESYNC(msg or "")
    return env.ClaudeSyncDB
  end

  return h
end

return M
