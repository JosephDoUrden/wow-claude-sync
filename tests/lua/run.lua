-- Headless tests for the ClaudeSync add-on. Plain Lua 5.1, no dependencies:
--   lua tests/lua/run.lua
-- Each test loads ClaudeSync.lua into a fresh stubbed WoW environment (see wow_stub.lua).

local dir = (arg and arg[0] or ""):match("^(.*)[/\\]") or "."
package.path = dir .. "/?.lua;" .. package.path
local stub = require("wow_stub")
local ADDON_FILE = dir .. "/../../addon/ClaudeSync/ClaudeSync.lua"

-- Assertions ---------------------------------------------------------------------------------------

local function show(v)
  if type(v) == "string" then return string.format("%q", v) end
  return tostring(v)
end

-- Returns nil when equal, otherwise a description of the first difference.
local function diff(actual, expected, path)
  if type(actual) ~= "table" or type(expected) ~= "table" then
    if actual ~= expected then
      return path .. ": expected " .. show(expected) .. ", got " .. show(actual)
    end
    return nil
  end
  for k, v in pairs(expected) do
    local d = diff(actual[k], v, path .. "." .. tostring(k))
    if d then return d end
  end
  for k, v in pairs(actual) do
    if expected[k] == nil then
      return path .. "." .. tostring(k) .. ": unexpected value " .. show(v)
    end
  end
  return nil
end

local function eq(actual, expected, label)
  local d = diff(actual, expected, label or "value")
  if d then error(d, 2) end
end

local function ok(cond, msg)
  if not cond then error(msg or "assertion failed", 2) end
end

local function sortedBy(list, key)
  local copy = {}
  for i, v in ipairs(list) do copy[i] = v end
  table.sort(copy, function(a, b) return a[key] < b[key] end)
  return copy
end

-- Fixtures -----------------------------------------------------------------------------------------

local function loaded(profile)
  local h = stub.new(profile)
  h.load(ADDON_FILE)
  return h
end

local function expectedQuests(profile)
  return {
    { id = 101, title = "Lost Crate", level = 22, zone = "Wetlands", complete = true, failed = false, group = 0,
      obj = { { text = "Crate recovered: 1/1", type = "item", done = true } } },
    { id = 102, title = "Trouble at the Shore", level = 23, zone = "Wetlands", complete = false, failed = false,
      group = 0,
      obj = { { text = "Shore crawler slain: 4/10", type = "monster", done = false },
              { text = "Glinting scale: 2/5", type = "item", done = false } } },
    -- Only the classic API reports a failed quest (isComplete == -1).
    { id = 103, title = "Escort Gone Wrong", level = 20, zone = "Loch Modan", complete = false,
      failed = profile == "classic", group = 3, obj = {} },
  }
end

local EXPECTED_PLAYER = {
  name = "Testchar", realm = "Testrealm", race = "Dwarf", class = "HUNTER", level = 23, xp = 4100, xpMax = 13000,
  rested = 0, money = 123456, hp = 812, zone = "Wetlands", subzone = "Harbour Docks", mapID = 1437,
  x = 10.45, y = 60.12,
}

local EXPECTED_GEAR = {
  { id = 9101, name = "Test Helm", icon = 17101, slot = "Head" },
  { id = 9105, name = "Test Tunic", icon = 17105, slot = "Chest" },
  { id = 9116, name = "Test Axe", icon = 17116, slot = "MainHand" },
  { id = 9118, name = "Test Rifle", icon = 17118, slot = "Ranged" },
  { id = 9119, name = "Test Tabard", icon = 17119, slot = "Tabard" },
}

local EXPECTED_BAGS = {
  { id = 9001, name = "Rough Cloth", icon = 17001, count = 10 },
  { id = 9002, name = "Minor Tonic", icon = 17002, count = 1 },
  { id = 9003, name = "Odd Pebble", icon = 17003, count = 1 },
}

local EXPECTED_ACTIONS = {
  { slot = 1, type = "spell", id = 75, name = "Auto Shot", key = "1", icon = 100001 },
  { slot = 2, type = "item", id = 9002, name = "Minor Tonic", key = "2", icon = 100002 },
  { slot = 61, type = "macro", id = 5, name = "Pet attack", key = "SHIFT-1", icon = 100061 },
  -- Stance/form pages (73+) borrow the main bar's keys; slot 75 maps to ACTIONBUTTON3, which is unbound.
  { slot = 73, type = "spell", id = 1494, name = "Track Beasts", key = "1", icon = 100073 },
  { slot = 74, type = "spell", id = 75, name = "Auto Shot", key = "2", icon = 100074 },
  { slot = 75, type = "spell", id = 3044, name = "Arcane Shot", icon = 100075 },
}

local EXPECTED = {
  classic = {
    skills = {
      { name = "Mining", cat = "Professions", rank = 75, max = 150 },
      { name = "Guns", cat = "Weapon Skills", rank = 110, max = 115 },
      { name = "Axes", cat = "Weapon Skills", rank = 1, max = 115 },
    },
    talents = {
      unspent = 9,
      tabs = {
        { name = "Beast Mastery", spent = 5, talents = {
          { name = "Improved Aspect", tier = 1, col = 2, rank = 3, max = 5, icon = 1001 },
          { name = "Endurance Training", tier = 1, col = 3, rank = 2, max = 5, icon = 1002 } } },
        { name = "Marksmanship", spent = 0, talents = {
          { name = "Lethal Shots", tier = 1, col = 2, rank = 0, max = 5, icon = 2001 } } },
      },
    },
    spells = {
      { tab = "General", name = "Attack", rank = "", icon = 3001 },
      { tab = "General", name = "Auto Shot", rank = "", icon = 3002 },
      { tab = "Marksmanship", name = "Arcane Shot", rank = "Rank 2", icon = 3003 },
    },
  },
  modern = {
    skills = {
      { name = "Mining", cat = "Professions", rank = 75, max = 150 },
      { name = "Fishing", cat = "Secondary Skills", rank = 30, max = 75 },
      { name = "Cooking", cat = "Secondary Skills", rank = 60, max = 75 },
    },
    talents = {
      loadout = "LOADOUT-77",
      unspent = 3,
      tabs = {
        { name = "tree500", spent = 3, talents = {
          { name = "Aimed Shot", rank = 2, max = 2, node = 11, spell = 19434, icon = 25434, x = 100, y = 200 },
          { name = "Steady Hands", rank = 1, max = 1, node = 13, x = 100, y = 400 } } },
      },
    },
    spells = {
      { tab = "General", name = "Attack", id = 6603, icon = 4601 },
      { tab = "Marksmanship", name = "Arcane Shot", rank = "Rank 2", id = 3044, icon = 9044 },
      { tab = "Marksmanship", name = "Aimed Shot", id = 19434, icon = 4602 },
    },
  },
}

-- Tests --------------------------------------------------------------------------------------------

local tests = {}
local function test(name, fn) tests[#tests + 1] = { name = name, fn = fn } end

for _, profile in ipairs({ "classic", "modern" }) do
  test(profile .. ": loading registers the slash command and events", function()
    local h = loaded(profile)
    eq(h.env.SLASH_CLAUDESYNC1, "/claude", "SLASH_CLAUDESYNC1")
    ok(type(h.env.SlashCmdList.CLAUDESYNC) == "function", "SlashCmdList.CLAUDESYNC is not a function")
    eq(h.frame.kind, "Frame", "frame kind")
    eq(h.frame.events, { "PLAYER_ENTERING_WORLD", "QUEST_LOG_UPDATE", "PLAYER_LEVEL_UP", "SKILL_LINES_CHANGED",
                         "CHARACTER_POINTS_CHANGED", "PLAYER_EQUIPMENT_CHANGED", "PLAYER_LOGOUT" }, "events")
    ok(type(h.frame.scripts.OnEvent) == "function", "no OnEvent handler")
    eq(h.env.ClaudeSyncDB, nil, "ClaudeSyncDB before any snapshot")
    eq(#h.timers, 0, "timers after load")
  end)

  test(profile .. ": /claude snapshots the whole character", function()
    local h = loaded(profile)
    local db = h.slash()
    ok(db, "ClaudeSyncDB was not set")
    eq(db.errors, {}, "errors")
    eq(db.version, 1, "version")
    eq(db.addonVersion, "9.8.7-stub", "addonVersion")
    eq(db.reason, "slash", "reason")
    eq(db.time, 1765000000, "time")
    eq(db.date, os.date("%Y-%m-%d %H:%M:%S", 1765000000), "date")
    eq(db.player, EXPECTED_PLAYER, "player")
    eq(db.quests, expectedQuests(profile), "quests")
    eq(db.completed, { 5, 42, 300 }, "completed")
    eq(db.gear, EXPECTED_GEAR, "gear")
    eq(sortedBy(db.bags, "id"), EXPECTED_BAGS, "bags")
    eq(db.skills, EXPECTED[profile].skills, "skills")
    eq(db.talents, EXPECTED[profile].talents, "talents")
    eq(db.spells, EXPECTED[profile].spells, "spells")
    eq(db.actions, EXPECTED_ACTIONS, "actions")
    eq(h.printed, { "|cffffd100Claude Sync:|r Testchar level 23: 3 quests in log, 3 completed. "
                    .. "Type /reload to write it to disk." }, "chat output")
    if profile == "classic" then
      eq(h.bookTypes, { "spell", "spell", "spell" }, "spell book type")
    else
      eq(h.banks, { 0, 0, 0, 0 }, "spell bank")
    end
  end)

  test(profile .. ": a throwing API is recorded and the other sections still fill in", function()
    local h = loaded(profile)
    local function boom() error("stub failure") end
    h.env.C_Map.GetBestMapForUnit = boom          -- inside snapPlayer's own try("pos")
    if profile == "classic" then h.env.GetSkillLineInfo = boom else h.env.GetProfessionInfo = boom end
    if profile == "classic" then h.env.GetItemIcon = boom else h.env.C_Item.GetItemIconByID = boom end
    local okCall, err = pcall(h.slash)
    ok(okCall, "slash command threw: " .. tostring(err))
    local db = h.env.ClaudeSyncDB
    eq(#db.errors, 2, "error count")
    ok(db.errors[1]:match("^pos: .*stub failure"), "unexpected error: " .. db.errors[1])
    ok(db.errors[2]:match("^skills: .*stub failure"), "unexpected error: " .. db.errors[2])
    eq(db.skills, nil, "skills")
    eq(db.player.name, "Testchar", "player.name")
    eq(db.player.mapID, nil, "player.mapID")
    eq(db.player.x, nil, "player.x")
    eq(db.quests, expectedQuests(profile), "quests")
    eq(db.completed, { 5, 42, 300 }, "completed")
    -- Icon look-ups are guarded on their own: the item is kept without an icon.
    eq(db.gear[1], { id = 9101, name = "Test Helm", slot = "Head" }, "gear[1]")
    eq(#db.bags, 3, "bag entries")
    eq(db.talents, EXPECTED[profile].talents, "talents")
    eq(db.spells, EXPECTED[profile].spells, "spells")
    eq(db.actions, EXPECTED_ACTIONS, "actions")
    ok(h.printed[2] and h.printed[2]:match("^|cffff4444Errors:|r pos: .* | skills: "), "errors not printed")
  end)

  test(profile .. ": a failing whole section does not stop the snapshot", function()
    local h = loaded(profile)
    h.env.UnitName = function() error("no unit") end
    h.env.GetInventoryItemLink = function() error("no gear") end
    local okCall, err = pcall(h.slash)
    ok(okCall, "slash command threw: " .. tostring(err))
    local db = h.env.ClaudeSyncDB
    eq(db.player, nil, "player")
    eq(db.gear, nil, "gear")
    eq(#db.errors, 2, "error count")
    eq(db.quests, expectedQuests(profile), "quests")
    ok(h.printed[1]:match("nil level nil: 3 quests"), "unexpected chat output: " .. h.printed[1])
  end)

  test(profile .. ": an empty snapshot never replaces a good one", function()
    local h = loaded(profile)
    local good = h.slash()
    ok(#good.gear > 0, "first snapshot has no gear")
    h.state.player.xpMax = 0
    h.state.gear = {}
    local okCall, err = pcall(h.slash)
    ok(okCall, "slash command threw: " .. tostring(err))
    ok(rawequal(h.env.ClaudeSyncDB, good), "ClaudeSyncDB was replaced")
    eq(h.env.ClaudeSyncDB.player.xpMax, 13000, "kept xpMax")
    eq(#h.env.ClaudeSyncDB.gear, 5, "kept gear")
    eq(h.env.ClaudeSyncDB.reason, "slash", "kept reason")
    -- The logout path goes through the same guard.
    h.fire("PLAYER_LOGOUT")
    ok(rawequal(h.env.ClaudeSyncDB, good), "ClaudeSyncDB was replaced on logout")
  end)

  test(profile .. ": an empty snapshot is stored when there is nothing better", function()
    local h = loaded(profile)
    h.state.player.xpMax = 0
    h.state.gear = {}
    local db = h.slash()
    ok(db, "empty snapshot was not stored")
    eq(db.gear, {}, "gear")
    eq(db.player.xpMax, 0, "xpMax")
    eq(db.reason, "slash", "reason")
  end)

  test(profile .. ": event handler snapshots and schedules correctly", function()
    local h = loaded(profile)
    h.fire("PLAYER_LOGOUT")
    eq(h.env.ClaudeSyncDB.reason, "logout", "reason after PLAYER_LOGOUT")
    eq(#h.timers, 0, "PLAYER_LOGOUT must not use a timer")

    h.fire("QUEST_LOG_UPDATE")
    h.fire("QUEST_LOG_UPDATE")
    h.fire("QUEST_LOG_UPDATE")
    eq(#h.timers, 1, "timers after three QUEST_LOG_UPDATE")
    eq(h.timers[1].delay, 2, "debounce delay")
    eq(h.env.ClaudeSyncDB.reason, "logout", "snapshot taken before the timer fired")
    h.runTimers()
    eq(h.env.ClaudeSyncDB.reason, "QUEST_LOG_UPDATE", "reason after the debounce timer")
    h.fire("PLAYER_EQUIPMENT_CHANGED")
    eq(#h.timers, 1, "a new event after the timer fired schedules again")
    h.runTimers()
    eq(h.env.ClaudeSyncDB.reason, "PLAYER_EQUIPMENT_CHANGED", "reason after the second timer")

    h.fire("PLAYER_ENTERING_WORLD")
    eq(#h.timers, 1, "timers after PLAYER_ENTERING_WORLD")
    eq(h.timers[1].delay, 5, "login delay")
    h.runTimers()
    eq(h.env.ClaudeSyncDB.reason, "login", "reason after the login timer")
    if profile == "classic" then eq(h.queried, 1, "QueryQuestsCompleted calls") end
  end)
end

test("modern: the version comes from C_AddOns, and the add-on asks under its own name", function()
  local h = stub.new("modern")
  local asked = {}
  h.env.C_AddOns.GetAddOnMetadata = function(name, field)
    asked[#asked + 1] = name .. "/" .. field
    return "1.2.3"
  end
  h.env.GetAddOnMetadata = function() return "global" end
  h.load(ADDON_FILE)
  eq(h.slash().addonVersion, "1.2.3", "addonVersion")
  eq(asked, { "ClaudeSync/Version" }, "metadata calls")
end)

test("classic: the version comes from the global GetAddOnMetadata", function()
  local h = stub.new("classic")
  ok(h.env.C_AddOns == nil, "classic profile has C_AddOns")
  h.load(ADDON_FILE)
  eq(h.slash().addonVersion, "9.8.7-stub", "addonVersion")
end)

test("the version falls back to \"unknown\" and never throws", function()
  local cases = {
    ["no API"] = function(env) env.GetAddOnMetadata = nil end,
    ["API throws"] = function(env) env.GetAddOnMetadata = function() error("no metadata") end end,
    ["empty value"] = function(env) env.GetAddOnMetadata = function() return "" end end,
    ["not a string"] = function(env) env.GetAddOnMetadata = function() return 7 end end,
    ["field missing"] = function(_, state) state.metadata.ClaudeSync = {} end,
  }
  for label, setup in pairs(cases) do
    local h = stub.new("classic")
    setup(h.env, h.state)
    local okLoad, err = pcall(h.load, ADDON_FILE)
    ok(okLoad, label .. ": loading threw: " .. tostring(err))
    local db = h.slash()
    eq(db.addonVersion, "unknown", label)
    eq(db.errors, {}, label .. " errors")
  end
end)

-- Runner -------------------------------------------------------------------------------------------

local failed = 0
for _, t in ipairs(tests) do
  local okRun, err = pcall(t.fn)
  if okRun then
    print("ok   " .. t.name)
  else
    failed = failed + 1
    print("FAIL " .. t.name .. "\n     " .. tostring(err))
  end
end
print(string.format("\n%d tests, %d passed, %d failed", #tests, #tests - failed, failed))
os.exit(failed == 0 and 0 or 1)
