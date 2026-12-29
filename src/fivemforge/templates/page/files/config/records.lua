-- The files of an office: police, medics, court, admins. Every section is a list with fields of your own.
Config.Command = '{{ident}}' -- opens the page too
--@if framework=standalone
Config.Permission = '{{name}}.open' -- in server.cfg: add_ace group.police {{name}}.open allow
Config.Everybody = false -- true lets every player read and write: only for trying it out
--@else
Config.Jobs = { police = 0, sheriff = 0 } -- job name = lowest grade that may open the files
Config.Duty = true -- only while on duty
--@end
Config.DeleteGrade = 2 -- grade from which somebody may delete; without a framework the permission {{name}}.delete

---@alias FieldType 'text'|'area'|'number'|'date'|'choice'|'picture'
---@class Field
---@field id string never change it once there are files
---@field label string
---@field type FieldType
---@field required boolean?
---@field max integer? longest text, or largest number
---@field options { id: string, label: string, tone: 'good'|'bad'|'warn'|nil }[]? for choice
---@field list boolean? shown as a column of the list

---@type { id: string, label: string, icon: string, title: string, count: { field: string, value: string, label: string }?, fields: Field[] }[] title: the field a file is called by
Config.Sections = {
    {
        id = 'people', label = 'People', icon = 'users', title = 'name',
        count = { field = 'status', value = 'wanted', label = 'Wanted' },
        fields = {
            { id = 'name', label = 'Name', type = 'text', required = true, max = 60, list = true },
            { id = 'born', label = 'Born', type = 'date', list = true },
            { id = 'phone', label = 'Phone', type = 'text', max = 20, list = true },
            { id = 'status', label = 'Status', type = 'choice', list = true, options = {
                { id = 'clear', label = 'Clear', tone = 'good' }, { id = 'watched', label = 'Watched', tone = 'warn' }, { id = 'wanted', label = 'Wanted', tone = 'bad' },
            } },
            { id = 'photo', label = 'Photo (address of a picture)', type = 'picture', max = 300 },
            { id = 'notes', label = 'Notes', type = 'area', max = 2000 },
        },
    },
    {
        id = 'vehicles', label = 'Vehicles', icon = 'car', title = 'plate',
        count = { field = 'status', value = 'stolen', label = 'Stolen' },
        fields = {
            { id = 'plate', label = 'Plate', type = 'text', required = true, max = 8, list = true },
            { id = 'model', label = 'Model', type = 'text', max = 40, list = true },
            { id = 'owner', label = 'Owner', type = 'text', max = 60, list = true },
            { id = 'status', label = 'Status', type = 'choice', list = true, options = {
                { id = 'clear', label = 'Clear', tone = 'good' }, { id = 'stolen', label = 'Stolen', tone = 'bad' }, { id = 'impounded', label = 'Impounded', tone = 'warn' },
            } },
            { id = 'notes', label = 'Notes', type = 'area', max = 2000 },
        },
    },
    {
        id = 'cases', label = 'Cases', icon = 'folder', title = 'subject',
        count = { field = 'status', value = 'open', label = 'Open cases' },
        fields = {
            { id = 'subject', label = 'Subject', type = 'text', required = true, max = 80, list = true },
            { id = 'place', label = 'Place', type = 'text', max = 60, list = true },
            { id = 'fine', label = 'Fine', type = 'number', max = 1000000 },
            { id = 'status', label = 'Status', type = 'choice', list = true, options = {
                { id = 'open', label = 'Open', tone = 'warn' }, { id = 'court', label = 'In court' }, { id = 'closed', label = 'Closed', tone = 'good' },
            } },
            { id = 'report', label = 'Report', type = 'area', max = 4000 },
        },
    },
}
Config.MaxFiles = 5000 -- of one section
