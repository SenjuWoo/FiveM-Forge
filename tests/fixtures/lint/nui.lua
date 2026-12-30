-- Cases for lint/nui.py, read by tests/test_lint.py. The format is explained in scripts.lua; `--!` also ends lines of HTML and CSS here.

--@ NUI-NO-PAGE bad client.lua
RegisterCommand('menu', function()
    SendNUIMessage({ action = 'open' }) --!
    SetNuiFocus(true, true)
end, false)
AddEventHandler('onResourceStop', function() SetNuiFocus(false, false) end)
--@ NUI-NO-PAGE good client.lua
RegisterCommand('free', function() SetNuiFocus(false, false) end, false)

--@ NUI-FOCUS bad client.lua
RegisterCommand('menu', function()
    SetNuiFocus(true, true) --!
    SendNUIMessage({ action = 'open' })
end, false)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-FOCUS good client.lua
local function toggle(open) SetNuiFocus(open, open) end
RegisterCommand('menu', function() toggle(true) end, false)
RegisterNUICallback('close', function(_, cb) toggle(false) cb({}) end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-ANSWER bad client.lua
RegisterNUICallback('close', function() --!
    SetNuiFocus(false, false)
end)
RegisterNUICallback('save', function(data, cb)
    if not data.name then return end --!
    print(data.name)
    cb() --!
end)
RegisterNUICallback('list', function(_, cb)
    cb(true, { 1, 2 }) --!
end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-ANSWER good client.lua
RegisterNUICallback('close', function(_, cb)
    cb({})
    if IsPauseMenuActive() then return end
    SetNuiFocus(false, false)
end)
RegisterNUICallback('save', function(data, cb)
    if not data.name then return cb({ ok = false }) end
    if data.later then
        CreateThread(function() cb({ ok = true }) end)
        return
    end
    TriggerServerEvent('case:save', data.name)
    cb({ ok = true })
end)
--@ + server.lua
RegisterNetEvent('case:save', function(name) print(source, type(name)) end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-NAN bad client.lua
CreateThread(function()
    while true do
        Wait(500)
        local ped = PlayerPedId()
        SendNUIMessage({ action = 'health', value = GetEntityHealth(ped) / GetEntityMaxHealth(ped) }) --!
    end
end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-NAN good client.lua
CreateThread(function()
    while true do
        Wait(500)
        local ped = PlayerPedId()
        local max = GetEntityMaxHealth(ped)
        SendNUIMessage({ action = 'health', value = max > 0 and GetEntityHealth(ped) / max or 0 })
        SendNUIMessage({ action = 'speed', value = GetEntitySpeed(ped) / 0.2778, part = GetEntityHealth(ped) / math.max(max, 1) })
    end
end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-EARLY bad client.lua
SendNUIMessage({ action = 'name', data = 'Case' }) --!
CreateThread(function()
    SendNUIMessage({ action = 'config' }) --!
end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-EARLY good client.lua
RegisterNUICallback('ready', function(_, cb)
    cb({})
    SendNUIMessage({ action = 'name', data = 'Case' })
end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-SPAM bad client.lua
CreateThread(function()
    while true do
        Wait(0)
        SendNUIMessage({ action = 'speed', value = GetEntitySpeed(PlayerPedId()) }) --!
    end
end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-SPAM good client.lua
local last
CreateThread(function()
    while true do
        Wait(100)
        local speed = math.floor(GetEntitySpeed(PlayerPedId()))
        if speed ~= last then
            last = speed
            SendNUIMessage({ action = 'speed', value = speed })
        end
    end
end)
--@ + web/index.html
<p>menu</p>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-ORDER bad web/index.html
<link rel="stylesheet" href="https://cfx-nui-kit/kit.css"> --!
<script src="https://cfx-nui-kit/kit.js"></script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-ORDER good web/index.html
<link rel="stylesheet" href="https://cfx-nui-kit/kit.css" onerror="setTimeout('location.reload()',1000)">
<script src="https://cfx-nui-kit/kit.js"></script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-FILE bad web/index.html
<link rel="stylesheet" href="style.css">
<script type="module" src="app.js"></script> --!
<img src="img/logo.webp"> --!
--@ + web/style.css
@font-face { font-family: Own; src: url("fonts/own.woff2") } --!
--@ + web/app.js
import "./parts/list.js"; --!
document.body.append("x");
--@ + web/parts/list.js
document.title = "x";
--@ + web/img/logo.webp
x
--@ + web/fonts/own.woff2
x
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html', 'web/style.css' }
--@ NUI-FILE good web/index.html
<!-- <script src="old.js"></script> -->
<link rel="icon" href="none.ico">
<link rel="stylesheet" href="./style.css?v=2">
<script type="module" src="app.js"></script>
<img :src="item.image"><img src="{{ picture }}">
<img src="nui://case/web/img/logo.webp">
--@ + web/style.css
body { background: url(data:image/png;base64,AAAA), url(img/logo.webp) }
--@ + web/app.js
import "./parts/list.js";
--@ + web/parts/list.js
document.title = "x";
--@ + web/img/logo.webp
x
--@ + manifest
ui_page 'web/index.html'
files { 'web/**/*' }

--@ NUI-BASE bad web/dist/index.html
<script type="module" src="/assets/index.js"></script> --!
--@ + web/dist/assets/index.js
document.title = "x";
--@ + manifest
ui_page 'web/dist/index.html'
files { 'web/dist/**/*' }
--@ NUI-BASE good web/dist/index.html
<script type="module" src="./assets/index.js"></script>
<img src="/web/dist/assets/a.webp">
--@ + web/dist/assets/index.js
document.title = "x";
--@ + web/dist/assets/a.webp
x
--@ + manifest
ui_page 'web/dist/index.html'
files { 'web/dist/**/*' }

--@ NUI-HTTP bad web/index.html
<script>
  fetch("http://case/close", { method: "POST", body: "{}" }); --!
</script>
--@ + client.lua
RegisterNUICallback('close', function(_, cb) SetNuiFocus(false, false) cb({}) end)
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-HTTP good web/index.html
<script>
  fetch("https://case/close", { method: "POST", body: "{}" });
</script>
--@ + client.lua
RegisterNUICallback('close', function(_, cb) SetNuiFocus(false, false) cb({}) end)
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-REMOTE bad web/index.html
<link rel="preconnect" href="https://fonts.gstatic.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter"> --!
<script src="https://code.jquery.com/jquery-3.7.1.min.js"></script> --!
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-REMOTE good web/index.html
<script src="jquery-3.7.1.min.js"></script>
<a href="https://example.com">site</a>
--@ + web/jquery-3.7.1.min.js
document.title = "x";
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }

--@ NUI-CROSS bad web/index.html
<script>
  fetch(`https://old_name/close`, { method: "POST", body: "{}" }); --!
</script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-CROSS good web/index.html
<script>
  fetch(`https://${GetParentResourceName()}/close`, { method: "POST", body: "{}" });
</script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-HTML bad web/index.html
<script src="app.js"></script>
--@ + web/app.js
const list = document.querySelector("ul");
window.addEventListener("message", ({ data }) => {
  for (const player of data.players) list.innerHTML += `<li>${player.name}</li>`; --!
});
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }
--@ NUI-HTML good web/index.html
<script src="app.js"></script>
--@ + web/app.js
const list = document.querySelector("ul");
window.addEventListener("message", ({ data }) => {
  list.innerHTML = "";
  list.innerHTML = '<li class="empty">nobody</li>';
  list.innerHTML = `<li>${data.players.length} players</li>`;
  list.innerHTML = `<li>${escapeHtml(data.title)}</li>`;
  for (const player of data.players) {
    const row = document.createElement("li");
    row.textContent = player.name;
    list.append(row);
  }
});
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }

--@ NUI-DIALOG bad web/index.html
<script>
  if (confirm("Sell it?")) document.title = "sold"; --!
</script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-DIALOG good web/index.html
<script>
  async function confirm(text) { return text.length > 0; }
  confirm("Sell it?").then((yes) => (document.title = String(yes)));
  document.confirm?.("x");
</script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-STORAGE bad web/index.html
<script>
  localStorage.setItem("money", "500"); --!
</script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-STORAGE good web/index.html
<script>
  localStorage.setItem("volume", "0.5");
</script>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ NUI-OLD-CHROME bad web/index.html enhanced
<link rel="stylesheet" href="style.css">
<script src="app.js"></script>
--@ + web/style.css
.box { color: red }
.box:has(img) { padding: 0; scale: 1.1 } --!
--@ + web/app.js
document.title = [3, 1].toSorted().join(); --!
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }
--@ NUI-OLD-CHROME good web/index.html enhanced
<link rel="stylesheet" href="style.css">
<script src="app.js"></script>
--@ + web/style.css
.box { height: 100vh; height: 100dvh; scale: 1; transform: scale(1.1); -webkit-mask-image: url(#a); mask-image: url(#a) }
@supports (color: oklch(0 0 0)) { .box { color: oklch(0.7 0.1 200) } }
--@ + web/app.js
const list = [3, 1];
document.title = (list.toSorted ? list.toSorted() : [...list].sort()).join();
--@ + manifest
ui_page 'web/index.html'
files { 'web/*' }
--@ NUI-OLD-CHROME good web/index.html
<style>.box:has(img) { padding: 0 }</style>
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html' }

--@ LOADSCREEN-END bad fxmanifest.lua
fx_version 'cerulean'
game 'gta5'
loadscreen 'web/index.html'
loadscreen_manual_shutdown 'yes' --!
files { 'web/index.html' }
--@ + web/index.html
<p>loading</p>
--@ LOADSCREEN-END good client.lua
AddEventHandler('playerSpawned', function() ShutdownLoadingScreenNui() end)
--@ + web/index.html
<p>loading</p>
--@ + manifest
loadscreen 'web/index.html'
loadscreen_manual_shutdown 'yes'
files { 'web/index.html' }
--@ NUI-RATE bad web/index.html
<script src="a.js"></script>
--@ + web/a.js
let x = 0;
function frame() {
  x += 4; //!
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html', 'web/a.js' }
--@ NUI-RATE bad web/index.html
<script src="a.js"></script>
--@ + web/a.js
const ball = { x: 0, vx: 2 };
function step() {
  ball.x += ball.vx; //!
}
const loop = () => {
  step();
  requestAnimationFrame(loop);
};
loop();
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html', 'web/a.js' }
--@ NUI-RATE good web/index.html
<script src="a.js"></script>
--@ + web/a.js
let x = 0, last = 0;
function frame(time) {
  x += 240 * (time - last) / 1000;
  last = time;
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html', 'web/a.js' }
--@ NUI-RATE good web/index.html
<script src="a.js"></script>
--@ + web/a.js
let last = performance.now(), y = 0;
function step(dt) {
  y += 90 * dt;
}
function frame() {
  const now = performance.now();
  step((now - last) / 1000);
  last = now;
  requestAnimationFrame(frame);
}
frame();
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html', 'web/a.js' }
--@ NUI-GAMEPAD bad web/index.html
<script src="a.js"></script>
--@ + web/a.js
setInterval(() => navigator.getGamepads(), 100); //!
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html', 'web/a.js' }
--@ NUI-GAMEPAD good web/index.html
<script src="a.js"></script>
--@ + web/a.js
window.addEventListener("message", (event) => console.log(event.data.pad));
--@ + manifest
ui_page 'web/index.html'
files { 'web/index.html', 'web/a.js' }
--@ NUI-NAME bad client.lua
exports['lb-phone']:AddCustomApp({ identifier = 'taxi', name = 'Taxi', ui = 'web/index.html' })
--@ + web/index.html
<script>fetch(`https://${GetParentResourceName()}/ready`)</script> //!
--@ + manifest
client_script 'client.lua'
ui_page 'web/index.html'
files { 'web/index.html' }
--@ NUI-NAME good client.lua
exports['lb-phone']:AddCustomApp({ identifier = 'taxi', name = 'Taxi', ui = 'web/index.html' })
--@ + web/index.html
<script>fetch(`https://${window.GetParentResourceName?.() ?? location.hostname}/ready`)</script>
--@ + manifest
client_script 'client.lua'
ui_page 'web/index.html'
files { 'web/index.html' }
