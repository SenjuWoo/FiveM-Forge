-- Cases for the network rules in JavaScript and TypeScript (jsflow.py), read by tests/test_lint.py. The form is explained in scripts.lua.

--@ CLIENT-AMOUNT bad server.js
onNet('case:sell', (item, count) => {
  const player = exports.qbx_core.GetPlayer(source)
  const total = count * 5
  player.Functions.AddMoney('cash', total) //!
})
--@ CLIENT-AMOUNT bad server.js
onClientCallback('case:sell', async (playerId, { count, price }) => {
  if (!count || !price) return false
  if (typeof count !== 'number') return false
  exports.ox_inventory.AddItem(playerId, 'money', Math.floor(count) * price) //!
  return true
})
--@ CLIENT-AMOUNT bad server.js
onNet('case:sell', async (data) => {
  if (data.count > 10) return
  exports.ox_inventory.AddItem(source, 'money', data.count) //!
})
--@ CLIENT-AMOUNT good server.js
const last = new Map()
onNet('case:sell', async (count) => {
  const src = source
  if (!Number.isInteger(count) || count < 1 || count > 10) return
  if ((last.get(src) ?? 0) + 10000 > Date.now()) return
  last.set(src, Date.now())
  exports.ox_inventory.AddItem(src, 'money', count * 5)
})
--@ CLIENT-AMOUNT good server.js
const last = new Map()
onNet('case:sell', (count) => {
  const src = source
  const now = Date.now()
  if (Number.isInteger(count) && count > 0 && count <= 10 && now - (last.get(src) ?? 0) > 10000) {
    last.set(src, now)
    exports.ox_inventory.AddItem(src, 'money', Math.min(count, 10))
  }
})

--@ CLIENT-ITEM bad server.js
RegisterNetEvent('case:take')
on('case:take', (name) => {
  exports.ox_inventory.AddItem(source, name, 1) //!
})
--@ CLIENT-ITEM good server.js
const PRICES = { bread: 5 }
onNet('case:take', (name) => {
  const price = PRICES[name]
  if (!price) return
  if (!exports.ox_inventory.RemoveItem(source, 'money', price)) return
  exports.ox_inventory.AddItem(source, name, 1)
})
--@ CLIENT-ITEM good server.js
const allowed = new Set(['bread'])
onNet('case:take', async (name) => {
  if (!allowed.has(name) || !IsPlayerAceAllowed(source, 'case.take')) return
  exports.ox_inventory.AddItem(source, name, 1)
})

--@ CLIENT-SQL bad server.js
onNet('case:find', async (name) => {
  await exports.oxmysql.query_async(`SELECT * FROM users WHERE name = '${name}'`) //!
})
--@ CLIENT-SQL good server.js
onNet('case:find', async (name) => {
  await exports.oxmysql.query_async('SELECT * FROM users WHERE name = ?', [name])
})

--@ CLIENT-EXEC bad server.js
onNet('case:run', (line) => {
  ExecuteCommand(`say ${line}`) //!
})
--@ CLIENT-EXEC good server.js
RegisterCommand('run', (src, args) => {
  ExecuteCommand(args.join(' '))
}, true)

--@ CLIENT-EVENT bad server.js
onNet('case:relay', (name, target) => emitNet(name, target)) //!
--@ CLIENT-EVENT good server.js
onNet('case:wave', () => emitNet('case:waved', -1, source))
--@ + client.lua
RegisterNetEvent('case:waved', function(who) print(who) end)

--@ REWARD-OPEN bad server.js
RegisterCommand('gift', (src) => {
  exports.ox_inventory.AddItem(src, 'apple', 1) //!
}, false)
--@ REWARD-OPEN good server.js
const jobs = new Map()
onNet('case:start', () => { jobs.set(source, Date.now()) })
onNet('case:finish', () => {
  const src = source
  const began = jobs.get(src)
  if (!began || Date.now() - began < 60000) return
  jobs.delete(src)
  exports.ox_inventory.AddItem(src, 'apple', 1)
})

--@ PAY-UNCHECKED bad server.js
onNet('case:buy', () => {
  const src = source
  exports.ox_inventory.RemoveItem(src, 'money', 5) //!
  exports.ox_inventory.AddItem(src, 'bread', 1)
})
--@ PAY-UNCHECKED good server.js
onNet('case:buy', () => {
  const src = source
  const paid = exports.ox_inventory.RemoveItem(src, 'money', 5)
  if (!paid) return
  exports.ox_inventory.AddItem(src, 'bread', 1)
})

--@ RACE bad server.js
onNet('case:buy', async () => {
  const player = exports.qbx_core.GetPlayer(source)
  if (player.PlayerData.money.cash < 100) return
  await exports.oxmysql.insert_async('INSERT INTO sales (what) VALUES (?)', ['bread'])
  player.Functions.RemoveMoney('cash', 100) //!
  player.Functions.AddItem('bread', 1)
})
--@ RACE good server.js
onNet('case:buy', async () => {
  const player = exports.qbx_core.GetPlayer(source)
  if (player.PlayerData.money.cash < 100) return
  if (!player.Functions.RemoveMoney('cash', 100)) return
  await exports.oxmysql.insert_async('INSERT INTO sales (what) VALUES (?)', ['bread'])
  player.Functions.AddItem('bread', 1)
})

--@ SQL-CONCAT bad server.js
async function load(name) {
  return await exports.oxmysql.query_async(`SELECT * FROM users WHERE name = '${name}'`) //!
}
load('x')
--@ SQL-CONCAT good server.js
const COLUMNS = 'id, name'
async function load(ids) {
  return await exports.oxmysql.query_async(`SELECT ${COLUMNS} FROM users WHERE id IN (${ids.map(() => '?').join(',')})`, ids)
}
load([1])
