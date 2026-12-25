"use strict";
(() => {
  // src/client/locale.ts
  function read(language) {
    const text = LoadResourceFile(GetCurrentResourceName(), `locales/${language}.json`);
    return text ? JSON.parse(text) : {};
  }
  var texts = { ...read("en"), ...read(GetConvar("ox:locale", "en")) };
  function t(key, ...values) {
    let next = 0;
    return (texts[key] ?? key).replace(/%s/g, () => values[next++] ?? "");
  }

  // src/shared/events.ts
  function eventName(name) {
    return `${GetCurrentResourceName()}:${name}`;
  }

  // src/client/net.ts
  function toServer(name, ...values) {
    emitNet(eventName(name), ...values);
  }
  function fromServer(name, handler) {
    onNet(eventName(name), handler);
  }

  // src/client/main.ts
  var ACCEPT = `${GetCurrentResourceName()}_accept`;
  var host;
  var hostUntil = 0;
  var blip;
  var blipTimer;
  var command;
  function notify(text) {
    BeginTextCommandThefeedPost("STRING");
    AddTextComponentSubstringPlayerName(text);
    EndTextCommandThefeedPostTicker(false, true);
  }
  function removeBlip() {
    if (blipTimer) clearTimeout(blipTimer);
    if (blip !== void 0) RemoveBlip(blip);
    blip = blipTimer = void 0;
  }
  function keyOf(name) {
    return `~INPUT_${(GetHashKey(name) >>> 0).toString(16).toUpperCase().padStart(8, "0")}~`;
  }
  RegisterCommand(`+${ACCEPT}`, () => {
    if (host === void 0 || GetGameTimer() > hostUntil) return;
    toServer("accept", host);
    host = void 0;
  }, false);
  RegisterCommand(`-${ACCEPT}`, () => {
  }, false);
  RegisterKeyMapping(`+${ACCEPT}`, t("accept_key"), "keyboard", "Y");
  fromServer("invite", (from, name, seconds) => {
    host = from;
    hostUntil = GetGameTimer() + seconds * 1e3;
    BeginTextCommandDisplayHelp("STRING");
    AddTextComponentSubstringPlayerName(t("invited", name, keyOf(`+${ACCEPT}`)));
    EndTextCommandDisplayHelp(0, false, true, 8e3);
  });
  fromServer("meet", (x, y, z, name, seconds) => {
    removeBlip();
    blip = AddBlipForCoord(x, y, z);
    SetBlipSprite(blip, 280);
    SetBlipColour(blip, 5);
    SetBlipRoute(blip, true);
    BeginTextCommandSetBlipName("STRING");
    AddTextComponentSubstringPlayerName(name);
    EndTextCommandSetBlipName(blip);
    blipTimer = setTimeout(removeBlip, seconds * 1e3);
    notify(t("marked", name));
  });
  fromServer("notice", (text, ...values) => notify(t(text, ...values)));
  fromServer("setup", (name) => {
    command = name;
    emit("chat:addSuggestion", `/${name}`, t("command_help"), [{ name: "id", help: t("command_id") }]);
  });
  on("onResourceStop", (resource) => {
    if (resource !== GetCurrentResourceName()) return;
    removeBlip();
    if (command) emit("chat:removeSuggestion", `/${command}`);
  });
  toServer("ready");
})();
