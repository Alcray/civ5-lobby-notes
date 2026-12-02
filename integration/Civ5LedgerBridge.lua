-- Civ5LedgerBridge. This private UI context observes Firaxis multiplayer events.
-- It has no controls, game-state setters, file access, or network calls.
local parent = ContextPtr:LookUpControl("..")
local mode = ContextPtr:GetID() == "LedgerGame" and "game" or "lobby"
local lastRoster, cached, left = nil, {}, {}
local elapsed, ended = 0, false
local function emit(kind, payload)
    print("CIV5LN1|" .. kind .. "|" .. mode .. "|" .. payload)
end

local function close()
    if lastRoster ~= nil then emit("closed", "") end
    lastRoster, cached, left = nil, {}, {}
end

local function active()
    if ended then return false end
    if mode == "game" then
        return Game and Game.IsNetworkMultiPlayer()
    end
    -- An additional hidden StagingRoom is constructed inside the running game.
    return parent and parent:GetID() ~= "StagingRoom" and not parent:IsHidden()
        and PreGame.IsMultiplayerGame() and not PreGame.IsHotSeatGame()
end

local function playerRecord(slot, alias)
    local steamID = "-"
    if Steam and Steam.GetPlayerSteamID then
        local ok, user = pcall(Steam.GetPlayerSteamID, slot)
        if ok and (type(user) == "table" or type(user) == "userdata") then
            local id = user.ID
            -- An account ID is exact only as text. Lua 5.1 numbers are doubles.
            if type(id) == "string" and #id == 17 and id:match("^%d+$")
                and id > "76561197960265728" and id <= "76561202255233023" then
                steamID = id
            end
            if type(user.PlayerName) == "string" and user.PlayerName ~= "" then
                alias = user.PlayerName
            end
        end
    end
    if type(alias) ~= "string" or alias == "" or #alias > 256 then return nil end
    -- The Steam persona is UTF-8. Encode each original byte, including newlines.
    local hex = alias:gsub(".", function(c) return string.format("%02X", c:byte()) end)
    return tostring(slot) .. "," .. steamID .. "," .. hex
end

local function refresh(force)
    if not active() then close(); return end
    local list = Matchmaking.GetPlayerList()
    if not list then return end
    local rows, ownSlot = {}, Matchmaking.GetLocalID()
    for _, player in ipairs(list) do
        local slot = player.playerID
        if type(slot) == "number" and slot >= 0 and slot <= 63 and slot ~= ownSlot then
            local connected = Network.IsPlayerConnected(slot)
            if left[slot] == "waiting" and not connected then left[slot] = "offline" end
            if left[slot] == "offline" and connected then left[slot] = nil end
            if connected and not left[slot] and PreGame.GetSlotStatus(slot) == SlotStatus.SS_TAKEN then
                local row = playerRecord(slot, player.playerName)
                cached[slot] = row
                if row then rows[#rows + 1] = row end
            end
        end
    end
    table.sort(rows)
    local roster = table.concat(rows, ";")
    if force or roster ~= lastRoster then emit("roster", roster) end
    lastRoster = roster
end

local function updated() refresh(false) end
local function connected(slot)
    if type(slot) == "number" then cached[slot], left[slot] = nil, nil end
    updated()
end
local function disconnected(slot)
    if mode == "game" and slot == Matchmaking.GetLocalID() then
        ended = true
        close()
        return
    end
    if mode == "game" and active() and slot ~= Matchmaking.GetLocalID()
        and cached[slot] and not left[slot] then
        -- The game may already have replaced the slot with AI. Use its last owner.
        emit("left", cached[slot])
        cached[slot], left[slot] = nil, "waiting"
    end
    updated()
end

Events.ConnectedToNetworkHost.Add(connected)
Events.MultiplayerGamePlayerUpdated.Add(updated)
Events.MultiplayerGamePlayerDisconnected.Add(disconnected)
Events.MultiplayerHotJoinCompleted.Add(updated)
Events.MultiplayerGameAbandoned.Add(function()
    if mode == "game" then ended = true end
    close()
end)
if mode == "game" then
    Events.ExitToMainMenu.Add(function() ended = true; close() end)
end

ContextPtr:SetShowHideHandler(function(hidden)
    if mode == "lobby" and hidden then close() else updated() end
end)
ContextPtr:SetUpdate(function(seconds)
    elapsed = elapsed + seconds
    if elapsed >= 12 or lastRoster == nil and elapsed >= 1 then
        elapsed = 0
        refresh(true)
    end
end)
ContextPtr:SetShutdown(close)
