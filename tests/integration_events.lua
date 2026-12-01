-- From the repository root: lua5.1 tests/integration_events.lua
local source = "integration/Civ5LedgerBridge.lua"
local nativePrint = print
local messages, hooks, slots, ids, status, online, context
local visible, networked, parentID
local function create(id)
    context, parentID, visible, networked = id, id == "LedgerGame" and "InGame" or "StagingRoomScreen", true, true
    messages, hooks = {}, {}
    slots = {{playerID=0, playerName="Self"}, {playerID=1, playerName="A|;"}, {playerID=2, playerName="CPU"}, {playerID=3, playerName="Observer"}}
    ids, status, online = {[1]="76561197960265999"}, {[0]=1,[1]=1,[2]=3,[3]=4}, {[0]=true,[1]=true,[2]=false,[3]=true}
    ContextPtr = {
        LookUpControl=function() return {IsHidden=function() return not visible end, GetID=function() return parentID end} end,
        GetID=function() return context end,
        SetShowHideHandler=function(_, cb) hooks.show=cb end,
        SetUpdate=function(_, cb) hooks.tick=cb end,
        SetShutdown=function(_, cb) hooks.stop=cb end,
    }
    Events = setmetatable({}, {__index=function(_, name) return {Add=function(cb) hooks[name]=cb end} end})
    Game = {IsNetworkMultiPlayer=function() return networked end}
    PreGame = {IsMultiplayerGame=function() return networked end, IsHotSeatGame=function() return false end,
        GetSlotStatus=function(s) return status[s] end}
    Matchmaking = {GetPlayerList=function() return slots end, GetLocalID=function() return 0 end}
    Steam = {GetPlayerSteamID=function(s) return {ID=ids[s]} end}
    Network = {IsPlayerConnected=function(s) return online[s] end}
    SlotStatus = {SS_TAKEN=1}
    print = function(msg) messages[#messages+1] = msg end
    dofile(source)
end
local function last(expected) assert(messages[#messages] == expected, tostring(messages[#messages]) .. " <> " .. expected) end
local function count(prefix)
    local n = 0
    for _, msg in ipairs(messages) do if msg:sub(1,#prefix) == prefix then n=n+1 end end
    return n
end

create("LedgerLobby")
hooks.tick(1)
last("CIV5LN1|roster|lobby|1,76561197960265999,417C3B")
hooks.tick(12)
assert(#messages == 2)
online[1] = false
hooks.MultiplayerGamePlayerDisconnected(1)
last("CIV5LN1|roster|lobby|")
assert(count("CIV5LN1|left") == 0)
visible = false
hooks.show(true)
last("CIV5LN1|closed|lobby|")
visible, parentID = true, "StagingRoom"
hooks.tick(12)
assert(#messages == 4) -- the in-game staging room never becomes a lobby

create("LedgerGame")
hooks.tick(1)
last("CIV5LN1|roster|game|1,76561197960265999,417C3B")
-- The game updates the roster before sending the disconnect event.
online[1], status[1] = false, 3
hooks.MultiplayerGamePlayerUpdated()
hooks.MultiplayerGamePlayerDisconnected(1)
last("CIV5LN1|left|game|1,76561197960265999,417C3B")
hooks.MultiplayerGamePlayerDisconnected(1)
assert(count("CIV5LN1|left") == 1)
-- Same slot, different Steam user. Never attribute a new exit to the old one.
online[1], status[1], ids[1], slots[2].playerName = true, 1, "76561197960266000", "Б"
hooks.ConnectedToNetworkHost(1)
last("CIV5LN1|roster|game|1,76561197960266000,D091")
hooks.MultiplayerGamePlayerDisconnected(1)
assert(messages[#messages-1] == "CIV5LN1|left|game|1,76561197960266000,D091")
hooks.MultiplayerGamePlayerDisconnected(1)
assert(count("CIV5LN1|left") == 2)
-- Never project a floating point SteamID back into a fictitious account.
ids[1] = 76561197960266000
hooks.ConnectedToNetworkHost(1)
last("CIV5LN1|roster|game|1,-,D091")
hooks.ExitToMainMenu()
last("CIV5LN1|closed|game|")
hooks.tick(20)
hooks.MultiplayerGamePlayerDisconnected(1)
assert(count("CIV5LN1|left") == 2)

create("LedgerGame")
networked = false
hooks.tick(15)
hooks.MultiplayerGamePlayerDisconnected(1)
assert(#messages == 0)
print = nativePrint
print("Civ5LedgerBridge Lua 5.1 event tests passed")
