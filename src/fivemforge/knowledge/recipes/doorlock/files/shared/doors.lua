-- model and coords belong to the closed door itself, not to the place where the player stands.
Doors = {
    mrpd_front = {
        label = 'Front door',
        coords = vector3(434.7, -981.9, 30.8), -- where the text shows
        distance = 2.5,
        locked = false,
--@if framework=standalone
        right = 'doors.police', -- server.cfg: add_ace group.police doors.police allow
--@else
        jobs = { police = 0 }, -- job = lowest grade
--@end
        parts = {
            { model = 'v_ilev_ph_door01', coords = vector3(434.7, -980.6, 30.8) },
            { model = 'v_ilev_ph_door002', coords = vector3(434.7, -983.2, 30.8) },
        },
    },
    mrpd_cells = {
        label = 'Cells',
        coords = vector3(463.45, -992.6, 25.1),
        distance = 1.8,
        locked = true,
        closeAfter = 20, -- seconds until it locks itself again
--@if framework=standalone
        right = 'doors.police',
--@else
        jobs = { police = 1 },
--@end
        parts = {
            { model = 'v_ilev_ph_cellgate', coords = vector3(463.45, -992.6, 25.1) },
        },
    },
}

---The key in GlobalState that holds whether a door is locked.
---@param id string
---@return string
function DoorKey(id)
    return ('{{name}}:%s'):format(id)
end
