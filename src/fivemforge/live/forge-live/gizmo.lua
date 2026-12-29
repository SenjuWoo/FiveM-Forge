-- Moving a thing with the mouse, and drawing what has no model. Angles are those of GetEntityRotation(entity, 2): pitch, roll, yaw in degrees.
Live.gizmo = { on = false }

local sin, cos, rad, deg = math.sin, math.cos, math.rad, math.deg

-- The right, forward and up vectors of a rotation.
function Live.axes(rot)
    local x, y, z = rad(rot[1]), rad(rot[2]), rad(rot[3])
    local sx, cx, sy, cy, sz, cz = sin(x), cos(x), sin(y), cos(y), sin(z), cos(z)
    return { cz * cy - sz * sx * sy, sz * cy + cz * sx * sy, -cx * sy },
        { -sz * cx, cz * cx, sx },
        { cz * sy + sz * sx * cy, sz * sy - cz * sx * cy, cx * cy }
end

-- The way back. Straight up or down, roll and yaw turn around the same line: all of it is given to yaw.
function Live.angles(right, forward, up)
    local s = math.max(-1.0, math.min(1.0, forward[3]))
    if math.abs(s) > 0.99999 then return { deg(math.asin(s)), 0.0, deg(math.atan(right[2], right[1])) } end
    return { deg(math.asin(s)), deg(math.atan(-right[3], up[3])), deg(math.atan(-forward[1], forward[2])) }
end

local function unit(v)
    local n = math.sqrt(v[1] * v[1] + v[2] * v[2] + v[3] * v[3])
    if not (n > 0.0001 and n < math.huge) then return nil end
    return { v[1] / n, v[2] / n, v[3] / n }
end

-- ---- the gizmo of the client ----------------------------------------------------------------------------------------------

-- DRAW_GIZMO writes into 64 bytes: right, forward, up and position, each with a fourth number.
local buffer = string.blob and string.blob(64)

local function put(row, v, last)
    for i = 1, 3 do buffer:blob_pack((row * 4 + i - 1) * 4 + 1, '<f', v[i]) end
    buffer:blob_pack((row * 4 + 3) * 4 + 1, '<f', last)
end

local function get(row)
    local v = {}
    for i = 1, 3 do v[i] = (buffer:blob_unpack((row * 4 + i - 1) * 4 + 1, '<f')) end
    return v
end

-- Draws it for one frame. Returns the new position and rotation when the mouse has changed them.
function Live.gizmo.frame(at, rot)
    local right, forward, up = Live.axes(rot)
    put(0, right, 0.0)
    put(1, forward, 0.0)
    put(2, up, 0.0)
    put(3, at, 1.0)
    if not DrawGizmo(buffer, 'forge-live') then return end
    right, forward, up = unit(get(0)), unit(get(1)), unit(get(2))
    if not (right and forward and up) then return end
    return get(3), Live.angles(right, forward, up)
end

-- The client counts who wants the mouse and forgets nobody, not even a resource that stops. So: one in, one out, on every way.
function Live.gizmo.open()
    if Live.gizmo.on then return true end
    if not buffer or not DrawGizmo or not EnterCursorMode then return false end
    EnterCursorMode()
    Live.gizmo.on = true
    return true
end

function Live.gizmo.close()
    if not Live.gizmo.on then return end
    Live.gizmo.on = false
    ExecuteCommand('-gizmoSelect')
    LeaveCursorMode()
end

-- move or turn: the client has a pair of commands for each and no key on them
function Live.gizmo.mode(name)
    local command = name == 'turn' and 'gizmoRotation' or 'gizmoTranslation'
    ExecuteCommand('+' .. command)
    CreateThread(function()
        Wait(50)
        ExecuteCommand('-' .. command)
    end)
end

RegisterCommand('+forge_live_grab', function() if Live.gizmo.on then ExecuteCommand('+gizmoSelect') end end, false)
RegisterCommand('-forge_live_grab', function() if Live.gizmo.on then ExecuteCommand('-gizmoSelect') end end, false)
RegisterKeyMapping('+forge_live_grab', 'forge-live: hold an arrow of the gizmo', 'MOUSE_BUTTON', 'MOUSE_LEFT')

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then Live.gizmo.close() end
end)

-- ---- drawing ---------------------------------------------------------------------------------------------------------------

local EDGES = { { 1, 2 }, { 2, 4 }, { 4, 3 }, { 3, 1 }, { 5, 6 }, { 6, 8 }, { 8, 7 }, { 7, 5 }, { 1, 5 }, { 2, 6 }, { 3, 7 }, { 4, 8 } }
local FACES = { { 1, 2, 4, 3 }, { 5, 6, 8, 7 }, { 1, 2, 6, 5 }, { 3, 4, 8, 7 }, { 1, 3, 7, 5 }, { 2, 4, 8, 6 } }

-- The eight corners of a box between two points in its own space.
function Live.corners(at, rot, low, high)
    local right, forward, up = Live.axes(rot)
    local out = {}
    for i = 0, 7 do
        local x = (i & 1) == 0 and low[1] or high[1]
        local y = (i & 2) == 0 and low[2] or high[2]
        local z = (i & 4) == 0 and low[3] or high[3]
        out[i + 1] = vector3(at[1] + right[1] * x + forward[1] * y + up[1] * z, at[2] + right[2] * x + forward[2] * y + up[2] * z,
            at[3] + right[3] * x + forward[3] * y + up[3] * z)
    end
    return out
end

function Live.box(at, rot, low, high, r, g, b, filled)
    local c = Live.corners(at, rot, low, high)
    for _, e in ipairs(EDGES) do
        local p, q = c[e[1]], c[e[2]]
        DrawLine(p.x, p.y, p.z, q.x, q.y, q.z, r, g, b, 255)
    end
    if not filled then return end
    for _, f in ipairs(FACES) do
        local p, q, s, t = c[f[1]], c[f[2]], c[f[3]], c[f[4]]
        for _, tri in ipairs({ { p, q, s }, { p, s, t }, { s, q, p }, { t, s, p } }) do -- a triangle is seen from one side only
            local i, j, k = tri[1], tri[2], tri[3]
            DrawPoly(i.x, i.y, i.z, j.x, j.y, j.z, k.x, k.y, k.z, r, g, b, 40)
        end
    end
end

function Live.line(y, text, red, green, blue)
    SetTextFont(0)
    SetTextScale(0.0, 0.33)
    SetTextColour(red or 255, green or 255, blue or 255, 255)
    BeginTextCommandDisplayText('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandDisplayText(0.053, y)
end

-- Text into the clipboard of this PC: the page does it, scripts of the game cannot.
function Live.copy(text)
    SendNUIMessage({ copy = text })
end
