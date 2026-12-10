-- Claude Sync: writes a snapshot of your character to SavedVariables (read-only: it automates nothing).
-- File: WTF\Account\<account>\<realm>\<character>\SavedVariables\ClaudeSync.lua
-- The game writes it to disk on /reload, logout, exit or character switch.

local ADDON = ...
local errors = {}

local function try(name, fn)
  local ok, res = pcall(fn)
  if ok then return res end
  errors[#errors + 1] = name .. ": " .. tostring(res)
  return nil
end

-- The version is written once, in the .toc; read it from the client so it cannot drift.
local function metadataVersion()
  local get = (C_AddOns and C_AddOns.GetAddOnMetadata) or GetAddOnMetadata
  if not get or not ADDON then return "unknown" end
  local ok, v = pcall(get, ADDON, "Version")
  if ok and type(v) == "string" and v ~= "" then return v end
  return "unknown"
end

local addonVersion = metadataVersion()

-- Icons are recorded as file IDs (or texture paths on older clients); the companion turns them into names.
local function itemIcon(id)
  if not id then return nil end
  if C_Item and C_Item.GetItemIconByID then return C_Item.GetItemIconByID(id) end
  if GetItemIcon then return GetItemIcon(id) end
end

local function spellIcon(id)
  if not id then return nil end
  if C_Spell and C_Spell.GetSpellTexture then return C_Spell.GetSpellTexture(id) end
  if GetSpellTexture then return GetSpellTexture(id) end
end

local function itemStr(link)
  if not link then return nil end
  local id = tonumber(link:match("item:(%d+)"))
  local name = link:match("%[(.-)%]")
  local icon
  pcall(function() icon = itemIcon(id) end)
  return { id = id, name = name, icon = icon }
end

local function snapPlayer()
  local x, y, mapID
  try("pos", function()
    mapID = C_Map.GetBestMapForUnit("player")
    if mapID then
      local p = C_Map.GetPlayerMapPosition(mapID, "player")
      if p then x, y = p:GetXY() end
    end
  end)
  local _, race = UnitRace("player")
  local _, class = UnitClass("player")
  return {
    name = UnitName("player"),
    realm = GetRealmName(),
    race = race, class = class,
    level = UnitLevel("player"),
    xp = UnitXP("player"), xpMax = UnitXPMax("player"),
    rested = GetXPExhaustion() or 0,
    money = GetMoney(),
    hp = UnitHealthMax("player"),
    zone = GetZoneText(), subzone = GetSubZoneText(),
    mapID = mapID,
    x = x and math.floor(x * 10000) / 100 or nil,
    y = y and math.floor(y * 10000) / 100 or nil,
  }
end

local function questLogTitle(i)
  if GetQuestLogTitle then
    local title, level, suggestedGroup, isHeader, _, isComplete, _, questID = GetQuestLogTitle(i)
    return title, level, isHeader, isComplete, questID, suggestedGroup
  end
  local info = C_QuestLog.GetInfo(i)
  if not info then return end
  return info.title, info.level, info.isHeader, info.isComplete, info.questID, info.suggestedGroup
end

local function snapQuests()
  local list, header = {}, nil
  local n = GetNumQuestLogEntries and GetNumQuestLogEntries() or C_QuestLog.GetNumQuestLogEntries()
  for i = 1, n do
    local title, level, isHeader, isComplete, questID, group = questLogTitle(i)
    if isHeader then
      header = title
    elseif title then
      local q = { id = questID, title = title, level = level, zone = header,
                  complete = (isComplete == 1 or isComplete == true), failed = (isComplete == -1),
                  group = group, obj = {} }
      local nObj = GetNumQuestLeaderBoards and GetNumQuestLeaderBoards(i) or 0
      for j = 1, nObj do
        local text, typ, finished = GetQuestLogLeaderBoard(j, i)
        q.obj[#q.obj + 1] = { text = text, type = typ, done = finished and true or false }
      end
      list[#list + 1] = q
    end
  end
  return list
end

local function snapCompleted()
  local ids = {}
  local t = GetQuestsCompleted and GetQuestsCompleted()
  if t then
    for id in pairs(t) do ids[#ids + 1] = id end
  elseif C_QuestLog.GetAllCompletedQuestIDs then
    ids = C_QuestLog.GetAllCompletedQuestIDs()
  end
  table.sort(ids)
  return ids
end

local SLOTS = { "Head","Neck","Shoulder","Shirt","Chest","Waist","Legs","Feet","Wrist","Hands",
                "Finger1","Finger2","Trinket1","Trinket2","Back","MainHand","OffHand","Ranged","Tabard" }

local function snapGear()
  local g = {}
  for slot = 1, 19 do
    local it = itemStr(GetInventoryItemLink("player", slot))
    if it then it.slot = SLOTS[slot]; g[#g + 1] = it end
  end
  return g
end

local function snapBags()
  local items = {}
  for bag = 0, 4 do
    local num = C_Container and C_Container.GetContainerNumSlots(bag) or GetContainerNumSlots(bag)
    for s = 1, (num or 0) do
      local link, count
      if C_Container and C_Container.GetContainerItemInfo then
        local info = C_Container.GetContainerItemInfo(bag, s)
        if info then link, count = info.hyperlink, info.stackCount end
      else
        local _, c = GetContainerItemInfo(bag, s)
        link, count = GetContainerItemLink(bag, s), c
      end
      local it = itemStr(link)
      if it then
        local key = it.id or it.name
        if items[key] then items[key].count = items[key].count + (count or 1)
        else it.count = count or 1; items[key] = it end
      end
    end
  end
  local list = {}
  for _, v in pairs(items) do list[#list + 1] = v end
  return list
end

local function spellName(id)
  if not id then return nil end
  if C_Spell and C_Spell.GetSpellName then return C_Spell.GetSpellName(id) end
  if GetSpellInfo then return (GetSpellInfo(id)) end
end

local function itemName(id)
  if not id then return nil end
  if C_Item and C_Item.GetItemNameByID then return C_Item.GetItemNameByID(id) end
  if GetItemInfo then return (GetItemInfo(id)) end
end

local function snapSkills()
  local list = {}
  if GetNumSkillLines then
    local header
    for i = 1, GetNumSkillLines() do
      local name, isHeader, _, rank, _, _, max = GetSkillLineInfo(i)
      if isHeader then header = name
      else list[#list + 1] = { name = name, cat = header, rank = rank, max = max } end
    end
  elseif GetProfessions then
    local idx = { GetProfessions() }
    for i = 1, 5 do
      if idx[i] then
        local name, _, rank, max = GetProfessionInfo(idx[i])
        local cat = (i <= 2) and "Professions" or "Secondary Skills"
        list[#list + 1] = { name = name, cat = cat, rank = rank, max = max }
      end
    end
  end
  return list
end

local function snapTalents()
  local out = { tabs = {} }
  if GetNumTalentTabs and GetTalentInfo then
    for t = 1, GetNumTalentTabs() do
      local a, b = GetTalentTabInfo(t)
      local tab = { name = type(a) == "string" and a or b, spent = 0, talents = {} }
      for i = 1, GetNumTalents(t) do
        local name, icon, tier, col, rank, maxRank = GetTalentInfo(t, i)
        if name then
          tab.talents[#tab.talents + 1] = { name = name, tier = tier, col = col, rank = rank, max = maxRank,
                                            icon = icon }
          tab.spent = tab.spent + (rank or 0)
        end
      end
      out.tabs[#out.tabs + 1] = tab
    end
    out.unspent = UnitCharacterPoints and UnitCharacterPoints("player") or nil
    return out
  end
  -- Modern trait system (C_ClassTalents / C_Traits)
  local cfg = C_ClassTalents and C_ClassTalents.GetActiveConfigID and C_ClassTalents.GetActiveConfigID()
  if not cfg then return out end
  out.loadout = C_Traits.GenerateImportString and C_Traits.GenerateImportString(cfg)
  local info = C_Traits.GetConfigInfo(cfg)
  local free = 0
  for _, tree in ipairs(info and info.treeIDs or {}) do
    for _, c in ipairs(C_Traits.GetTreeCurrencyInfo(cfg, tree, false) or {}) do
      free = free + (c.quantity or 0)
    end
    local tab = { name = "tree" .. tree, spent = 0, talents = {} }
    for _, nid in ipairs(C_Traits.GetTreeNodes(tree) or {}) do
      local n = C_Traits.GetNodeInfo(cfg, nid)
      if n and (n.activeRank or 0) > 0 then
        local name, sid
        local e = n.activeEntry and C_Traits.GetEntryInfo(cfg, n.activeEntry.entryID)
        if e and e.definitionID then
          local d = C_Traits.GetDefinitionInfo(e.definitionID)
          if d then sid = d.spellID; name = spellName(sid) or d.overrideName end
        end
        tab.talents[#tab.talents + 1] = { name = name, rank = n.activeRank, max = n.maxRanks, node = nid, spell = sid,
                                          icon = spellIcon(sid), x = n.posX, y = n.posY }
        tab.spent = tab.spent + n.activeRank
      end
    end
    out.tabs[#out.tabs + 1] = tab
  end
  out.unspent = free
  return out
end

local function snapSpells()
  local list = {}
  if C_SpellBook and C_SpellBook.GetNumSpellBookSkillLines then
    local bank = (Enum and Enum.SpellBookSpellBank and Enum.SpellBookSpellBank.Player) or 0
    local spellType = (Enum and Enum.SpellBookItemType and Enum.SpellBookItemType.Spell) or 1
    for l = 1, C_SpellBook.GetNumSpellBookSkillLines() do
      local line = C_SpellBook.GetSpellBookSkillLineInfo(l)
      if line and not line.isGuild then
        for i = line.itemIndexOffset + 1, line.itemIndexOffset + line.numSpellBookItems do
          local s = C_SpellBook.GetSpellBookItemInfo(i, bank)
          if s and s.itemType == spellType then
            local sub = (s.subName and s.subName ~= "") and s.subName or nil
            list[#list + 1] = { tab = line.name, name = s.name, rank = sub, id = s.spellID,
                                icon = s.iconID or spellIcon(s.spellID) }
          end
        end
      end
    end
  elseif GetNumSpellTabs then
    local book = BOOKTYPE_SPELL or "spell"
    for t = 1, GetNumSpellTabs() do
      local tabName, _, offset, num = GetSpellTabInfo(t)
      for i = offset + 1, offset + num do
        local name, rank = GetSpellBookItemName(i, book)
        if name then
          local icon = GetSpellBookItemTexture and GetSpellBookItemTexture(i, book)
          list[#list + 1] = { tab = tabName, name = name, rank = rank, icon = icon }
        end
      end
    end
  end
  return list
end

local BINDS = { "ACTIONBUTTON", "MULTIACTIONBAR3BUTTON", "MULTIACTIONBAR4BUTTON",
                "MULTIACTIONBAR2BUTTON", "MULTIACTIONBAR1BUTTON" }
-- slot ranges: 1-12 main bar, 25-36 right, 37-48 right 2, 49-60 bottom right, 61-72 bottom left
local BIND_START = { 1, 25, 37, 49, 61 }

local function snapActions()
  local keyFor = {}
  for b, prefix in ipairs(BINDS) do
    for i = 1, 12 do
      local k = GetBindingKey(prefix .. i)
      if k then keyFor[BIND_START[b] + i - 1] = k end
    end
  end
  local list = {}
  for slot = 1, 120 do
    if HasAction(slot) then
      local typ, id = GetActionInfo(slot)
      local name
      if typ == "spell" then name = spellName(id)
      elseif typ == "item" then name = itemName(id)
      elseif typ == "macro" then name = GetMacroInfo(id) end
      local key = keyFor[slot]
      -- 73-120: stance/form pages, which use the main bar's key bindings
      if not key and slot >= 73 then key = keyFor[((slot - 73) % 12) + 1] end
      list[#list + 1] = { slot = slot, type = typ, id = id, name = name, key = key, icon = GetActionTexture(slot) }
    end
  end
  return list
end

local function snapshot(reason)
  errors = {}
  local db = {
    version = 1,
    addonVersion = addonVersion,
    reason = reason,
    time = time(),
    date = date("%Y-%m-%d %H:%M:%S"),
  }
  db.player    = try("player", snapPlayer)
  db.quests    = try("quests", snapQuests)
  db.completed = try("completed", snapCompleted)
  db.gear      = try("gear", snapGear)
  db.bags      = try("bags", snapBags)
  db.skills    = try("skills", snapSkills)
  db.talents   = try("talents", snapTalents)
  db.spells    = try("spells", snapSpells)
  db.actions   = try("actions", snapActions)
  db.errors    = errors
  -- While the client is tearing down (logging out from a loading screen, a disconnect) the APIs can
  -- return an empty character. Never let such a snapshot overwrite a good one.
  local prev = ClaudeSyncDB
  local empty = (not db.player or (db.player.xpMax or 0) == 0) and #(db.gear or {}) == 0
  if empty and type(prev) == "table" and #(prev.gear or {}) > 0 then
    return prev
  end
  ClaudeSyncDB = db
  return db
end

local pending = false
local function schedule(reason)
  if pending then return end
  pending = true
  C_Timer.After(2, function() pending = false; snapshot(reason) end)
end

local f = CreateFrame("Frame")
f:RegisterEvent("PLAYER_ENTERING_WORLD")
f:RegisterEvent("QUEST_LOG_UPDATE")
f:RegisterEvent("PLAYER_LEVEL_UP")
f:RegisterEvent("SKILL_LINES_CHANGED")
f:RegisterEvent("CHARACTER_POINTS_CHANGED")
f:RegisterEvent("PLAYER_EQUIPMENT_CHANGED")
f:RegisterEvent("PLAYER_LOGOUT")
f:SetScript("OnEvent", function(_, event)
  if event == "PLAYER_LOGOUT" then
    snapshot("logout")
  elseif event == "PLAYER_ENTERING_WORLD" then
    C_Timer.After(5, function() snapshot("login"); if QueryQuestsCompleted then pcall(QueryQuestsCompleted) end end)
  else
    schedule(event)
  end
end)

SLASH_CLAUDESYNC1 = "/claude"
SlashCmdList.CLAUDESYNC = function()
  local db = snapshot("slash")
  local p = db.player or {}
  print(string.format("|cffffd100Claude Sync:|r %s level %s: %d quests in log, %d completed. "
    .. "Type /reload to write it to disk.",
    tostring(p.name), tostring(p.level), db.quests and #db.quests or 0, db.completed and #db.completed or 0))
  if #db.errors > 0 then print("|cffff4444Errors:|r " .. table.concat(db.errors, " | ")) end
end
