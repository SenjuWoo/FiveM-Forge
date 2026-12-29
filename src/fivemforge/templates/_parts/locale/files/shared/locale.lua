-- Texts from locales/<Config.Locale>.json. A text that is missing there comes from en.json.
local function read(language)
    local text = LoadResourceFile(GetCurrentResourceName(), ('locales/%s.json'):format(language))
    if not text then print(('^3locales/%s.json does not exist^7'):format(language)) end
    return text and json.decode(text) or {}
end

local texts = read('en')
if (Config.Locale or 'en') ~= 'en' then
    for key, text in pairs(read(Config.Locale)) do texts[key] = text end
end

---@param key string
---@param ... string|number values for the %s and %d in the text
---@return string
function locale(key, ...)
    local text = texts[key]
    if not text then return key end
    return select('#', ...) > 0 and text:format(...) or text
end
