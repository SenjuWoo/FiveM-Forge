Config = {}

---Where clothes are saved. Tables and columns this database does not have are skipped, so the list can stay as it is; add those of
---your own scripts. How a column is written (illenium-appearance, fivem-appearance, qb-clothing, skinchanger) is seen from its content.
---`model` is the column with the ped model, for tables where the saved text does not say it itself.
---@type { name: string, key: string, model: string?, columns: string[] }[]
Config.Tables = {
    { name = 'playerskins', key = 'id', model = 'model', columns = { 'skin' } },
    { name = 'player_outfits', key = 'id', model = 'model', columns = { 'components', 'props', 'hair', 'skin' } },
    { name = 'management_outfits', key = 'id', model = 'model', columns = { 'components', 'props' } },
    { name = 'starter_outfits', key = 'id', model = 'model', columns = { 'components', 'props' } },
    { name = 'users', key = 'identifier', columns = { 'skin' } },
}
