-- Prices that fall with every piece sold and come back with time. Only the server knows them; a page gets numbers to show.
--   Price.of(name) -> integer                  what one piece brings now
--   Price.quote(name, count) -> integer?       what count pieces bring now; nil for a wrong name or count
--   Price.sell(name, count) -> integer?        the same, and the price falls at once: two sellers never get the same high price
--   Price.undo(name, count)                    when the sale fell through after Price.sell
--   Price.add(name, { price, fall, floor, hours })   one more good, from another script of this resource
Price = {}

local MOST <const> = 1000 -- pieces in one sale

-- fall: share of the price that one piece takes away; floor: the price never drops below this share; hours: until half of the fall is gone
---@type table<string, { price: integer, fall: number, floor: number, hours: number }>
local GOODS = {
    trout = { price = 40, fall = 0.01, floor = 0.4, hours = 2 },
    gold_ring = { price = 250, fall = 0.05, floor = 0.5, hours = 6 },
}

---@param name string
---@param good { price: integer, fall: number, floor: number, hours: number }
function Price.add(name, good) GOODS[name] = good end

---Pieces that still weigh on the price.
---@param name string
---@return number
local function sold(name)
    local at = GetResourceKvpInt('price_at:' .. name)
    return GetResourceKvpFloat('price_sold:' .. name) * 0.5 ^ (math.max(0, os.time() - at) / (GOODS[name].hours * 3600))
end

---@param name string
---@param pieces number
local function save(name, pieces)
    SetResourceKvpFloat('price_sold:' .. name, math.max(0.0, pieces))
    SetResourceKvpInt('price_at:' .. name, os.time())
end

---@param name string
---@param before number
---@return number
local function piece(name, before)
    local good = GOODS[name]
    return good.price * math.max(good.floor, (1 - good.fall) ^ before)
end

---@param name string
---@return integer
function Price.of(name) return math.floor(piece(name, sold(name))) end

---@param name string
---@param count integer
---@return integer?
function Price.quote(name, count)
    if not GOODS[name] or math.type(count) ~= 'integer' or count < 1 or count > MOST then return end

    local before, total = sold(name), 0.0
    for i = 0, count - 1 do total += piece(name, before + i) end -- every piece brings a little less than the one before
    return math.floor(total)
end

---@param name string
---@param count integer
---@return integer?
function Price.sell(name, count)
    local total = Price.quote(name, count)
    if total then save(name, sold(name) + count) end
    return total
end

---@param name string
---@param count integer
function Price.undo(name, count) save(name, sold(name) - count) end
