-- What a client typed about a new character. The page checks the same things first; only this counts.
Input = {}

---@param value any
---@return string?
local function name(value)
    if type(value) ~= 'string' or #value > 200 then return nil end
    value = value:gsub('%s+', ' '):gsub('^ ', ''):gsub(' $', '')
    local length = utf8.len(value)
    if not length or length < Config.NameLength.Min or length > Config.NameLength.Max then return nil end
    return value:match("^[%a\128-\255][%a\128-\255' %-]*$")
end

---@param value any
---@return string? date YYYY-MM-DD that exists in the calendar
local function date(value)
    if type(value) ~= 'string' then return nil end
    local year, month, day = value:match('^(%d%d%d%d)%-(%d%d)%-(%d%d)$')
    year, month, day = tonumber(year), tonumber(month), tonumber(day)
    if not year or year < Config.BirthYears.Min or year > Config.BirthYears.Max then return nil end

    local leap = year % 4 == 0 and (year % 100 ~= 0 or year % 400 == 0)
    local days = { 31, leap and 29 or 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 }
    return days[month] and day >= 1 and day <= days[month] and value or nil
end

---@param input any
---@return { firstName: string, lastName: string, birthDate: string, gender: 'male'|'female', nationality: string? }|false
---@return string? reason
function Input.character(input)
    if type(input) ~= 'table' then return false, 'other' end

    local data = { firstName = name(input.firstName), lastName = name(input.lastName), birthDate = date(input.birthDate), gender = input.gender }
    if not data.firstName or not data.lastName then return false, 'bad_name' end
    if not data.birthDate then return false, 'bad_birth_date' end
    if data.gender ~= 'male' and data.gender ~= 'female' then return false, 'bad_gender' end
--@if framework=qbcore
    data.nationality = name(input.nationality)
    if not data.nationality then return false, 'bad_nationality' end
--@end
    return data
end
