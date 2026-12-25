-- Pages that make values safe in their own way, next to those that do not. Read by tests/test_lint.py, format as in fixtures/lint.

--@ NUI-HTML bad web/index.html
<script src="util.js"></script><script src="app.js"></script>
--@ + web/util.js
const q = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
--@ + web/app.js
const list = document.querySelector('ul');
const card = r => `<li title="${q(r.name)}">${r.note}</li>`; //!
window.addEventListener('message', ({ data }) => {
  list.innerHTML = data.rows.map(card).join('');
});
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }
--@ NUI-HTML bad web/index.html
<ul></ul>
<script>
  const list = document.querySelector('ul')
  const badge = (text, tone = 'ok') => `<b class="${tone}">${text}</b>`
  function show(rows) {
    let html = ''
    for (const r of rows) html += '<li>' + badge(r.title) + '</li>' //!
    list.innerHTML = html
  }
  window.addEventListener('message', (e) => show(e.data.rows))
</script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }
--@ NUI-HTML bad web/index.html
<script src="app.js"></script>
--@ + web/app.js
window.addEventListener('message', ({ data }) => {
  document.querySelector('p').innerHTML = data.text; //!
});
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }

--@ NUI-HTML good web/index.html
<script src="util.js"></script><script src="app.js"></script>
--@ + web/util.js
const q = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
--@ + web/app.js
const list = document.querySelector('ul');
const ICONS = { car: '<i class="car"></i>', boat: '<i class="boat"></i>' };
const TABS = [{ key: 'home', label: 'Home' }, { key: 'shop', label: 'Shop' }];
const money = v => '$' + Number(v).toLocaleString('en-US');
const icon = kind => ICONS[kind] || '<i></i>';
const badge = (text, tone = 'ok') => `<b class="${tone}">${q(text)}</b>`;
function row(r, i) {
  const open = r.open ? 'open' : '';
  const age = Math.floor((Date.now() - r.at) / 1000);
  return `<li class="${open} ${i === 0 ? 'first' : ''}" data-id="${r.id}">${icon(r.kind)} ${q(r.name)} ${money(r.price)} ${badge(r.owner)} ${age} s</li>`;
}
window.addEventListener('message', ({ data }) => {
  list.innerHTML = data.rows.map((r) => `<li>${q(r.name)}</li>`).join('');
  list.innerHTML = data.rows.length ? data.rows.map(row).join('') : '<li>nothing here</li>';
  list.innerHTML = TABS.map((t, i) => `<li class="${i % 2 ? 'odd' : ''}" data-key="${t.key}">${t.label}</li>`).join('');
  let html = '';
  for (const r of data.rows) {
    html += '<li>' + q(r.name) + ' (' + (r.count + 1) + ')</li>';
  }
  list.innerHTML = html || '<li></li>';
  list.insertAdjacentHTML('beforeend', `<li>${data.done ? `<b>${q(data.by)}</b>` : ''}</li>`);
  const lines = [];
  data.rows.forEach((r, i) => lines.push(`<p style="top:${i * 10}px">${q(r.name)}</p>`));
  list.innerHTML = lines.join('\n');
});
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }
--@ NUI-HTML good web/index.html
<ul></ul><p>It's a page</p>
<script>
  const list = document.querySelector('ul')
  function clean(text) {
    const box = document.createElement('div')
    box.textContent = text
    return box.innerHTML
  }
  function esc(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;')
  }
  const fill = (el, html) => { el.innerHTML = html }
  window.addEventListener('message', (e) => {
    fill(list, `<li>${clean(e.data.name)}</li>`)
    fill(list, e.data.rows.map(({ name, price }) => '<li>' + esc(name) + price.toFixed(2) + '</li>').join(''))
  })
</script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }

--@ NUI-HTML good web/index.html
<script src="app.js"></script>
--@ + web/app.js
const FORMS = {
  tell: { title: 'Tell everybody', fields: [{ name: 'text', label: 'Message' }] },
  go: { title: 'Go', fields: [{ name: 'x', label: 'X' }, { name: 'y', label: 'Y' }], prepare: (v) => v },
};
const KIND = { open: ['badge on', 'Open'], done: ['badge off', 'Done'] };
let form = null;
const esc = (s) => String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
function pages(me) {
  const p = [['home', 'Home', 'fa-house', me.waiting]];
  if (me.boss) p.push(['staff', me.owner ? 'Your people' : 'Staff', 'fa-users']);
  return p;
}
function el(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === 'html') n.innerHTML = value;
    else n.setAttribute(key, value);
  }
  n.append(...kids);
  return n;
}
function open(key, values) {
  const f = FORMS[key];
  form = { title: f.title, fields: f.fields, values: {} };
  form.values[key] = values.text;
}
function draw(me, row) {
  const [cls, label] = KIND[row.kind];
  document.body.innerHTML = pages(me).map(([id, label, icon, n]) => `<button data-page="${id}"><i class="${icon}"></i>${label} ${n > 9 ? '9+' : ''}</button>`).join('')
    + form.fields.map((f) => `<label>${f.label}<input name="${f.name}" value="${esc(form.values[f.name] ?? '')}"></label>`).join('') + `<b class="${cls}">${label}</b>`;
  document.body.append(el('input', { value: row.name, title: row.text }), el('p', { html: '<b>all</b>' }));
}
window.addEventListener('message', ({ data }) => { open(data.form, data); draw(data.me, data.row); });
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }
--@ NUI-HTML bad web/index.html
<script src="app.js"></script>
--@ + web/app.js
const S = { rows: [], title: '' };
let view = null;
function paint() {
  const [first] = S.rows;
  document.body.innerHTML = `<h1>${S.title}</h1>` //!
    + S.rows.map((r) => `<li>${r.label}</li>`).join('')
    + `<p>${view.text}</p>`;
}
window.addEventListener('message', ({ data }) => { Object.assign(S, data); view = { text: data.note }; paint(); });
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }

--@ NUI-NAN bad client.lua
local bars = {}
RegisterCommand('bar', function()
    local count = #bars
    SendNUIMessage({ action = 'bar', value = GetGameTimer() / count }) --!
    SendNUIMessage({ action = 'bar', value = 10 / #bars }) --!
end, false)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-NAN good client.lua
local Config = { Seconds = 5, From = 10, To = 50, Steps = 4 }
local total = 8
local function start(bolts)
    local count = bolts or 5
    local time = Config.Seconds * 1000
    SendNUIMessage({ action = 'bar', value = GetGameTimer() / (Config.Seconds * 1000) })
    SendNUIMessage({ action = 'bar', value = 3 / (Config.To - Config.From), step = 1 / Config.Steps })
    SendNUIMessage({ action = 'bar', value = 3 / total, each = time / count, left = 2 / time })
end
RegisterCommand('bar', function() start(3) end, false)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-SPAM bad client.lua
CreateThread(function()
    while true do
        Wait(0)
        local at = GetEntityCoords(PlayerPedId())
        SendNUIMessage({ action = 'zone', x = at.x }) --!
    end
end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-SPAM good client.lua
local playing = false
RegisterCommand('bubble', function()
    local head = GetEntityCoords(PlayerPedId())
    CreateThread(function()
        while true do
            Wait(0)
            local on, x, y = GetScreenCoordFromWorldCoord(head.x, head.y, head.z)
            SendNUIMessage({ action = 'bubble', show = on, x = x, y = y })
        end
    end)
end, false)
RegisterCommand('game', function()
    playing = true
    while playing do
        Wait(0)
        if IsControlJustPressed(0, 38) then playing = false end
        SendNUIMessage({ action = 'needle', value = GetGameTimer() % 1000 })
    end
end, false)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
