"use strict";

// src/server/config.ts
function parseConfig(text) {
  if (!text) throw new Error("config.json is missing");
  const raw = JSON.parse(text);
  const seconds = (key) => {
    const value = raw[key];
    if (typeof value !== "number" || !(value >= 5 && value <= 3600)) throw new Error(`config.json: ${key} must be a number from 5 to 3600`);
    return value;
  };
  if (typeof raw.command !== "string" || !/^[a-z0-9_]+$/.test(raw.command)) {
    throw new Error("config.json: command must be a word in lower case");
  }
  return { command: raw.command, inviteSeconds: seconds("inviteSeconds"), blipSeconds: seconds("blipSeconds") };
}

// src/server/guard.ts
function toPlayerId(value) {
  return typeof value === "number" && Number.isInteger(value) && value >= 1 && value <= 65535 ? value : void 0;
}
var RateLimit = class {
  #perSecond;
  #burst;
  #players = /* @__PURE__ */ new Map();
  constructor(perSecond, burst) {
    this.#perSecond = perSecond;
    this.#burst = burst;
  }
  allow(player, now) {
    const last = this.#players.get(player) ?? { left: this.#burst, at: now };
    const left = Math.min(this.#burst, last.left + (now - last.at) / 1e3 * this.#perSecond);
    this.#players.set(player, { left: left >= 1 ? left - 1 : left, at: now });
    return left >= 1;
  }
  forget(player) {
    this.#players.delete(player);
  }
};

// src/server/invites.ts
var Invites = class {
  #milliseconds;
  #open = /* @__PURE__ */ new Map();
  // "from>to" -> game time at which it ends
  constructor(seconds) {
    this.#milliseconds = seconds * 1e3;
  }
  /** False while the same request is still open. */
  send(from, to, now) {
    const key = `${from}>${to}`;
    if ((this.#open.get(key) ?? 0) > now) return false;
    this.#open.set(key, now + this.#milliseconds);
    return true;
  }
  /** True once for a request that is still open. */
  accept(from, to, now) {
    const key = `${from}>${to}`;
    const until = this.#open.get(key) ?? 0;
    this.#open.delete(key);
    return until > now;
  }
  forget(player) {
    for (const key of this.#open.keys()) {
      if (key.split(">").includes(String(player))) this.#open.delete(key);
    }
  }
};

// src/shared/events.ts
function eventName(name) {
  return `${GetCurrentResourceName()}:${name}`;
}

// src/server/net.ts
function toClient(name, player, ...values) {
  emitNet(eventName(name), player, ...values);
}
function fromClient(name, handler) {
  onNet(eventName(name), (...values) => handler(source, ...values));
}

// src/server/main.ts
var config = parseConfig(LoadResourceFile(GetCurrentResourceName(), "config.json"));
var invites = new Invites(config.inviteSeconds);
var limit = new RateLimit(0.5, 3);
RegisterCommand(config.command, (player, args) => {
  if (player === 0) return;
  if (!limit.allow(player, GetGameTimer())) return toClient("notice", player, "slow_down");
  const target = toPlayerId(Number(args[0]));
  if (!target || target === player || !DoesPlayerExist(String(target))) return toClient("notice", player, "nobody");
  if (!invites.send(player, target, GetGameTimer())) return toClient("notice", player, "pending");
  toClient("invite", target, player, GetPlayerName(String(player)), config.inviteSeconds);
  toClient("notice", player, "sent");
}, false);
fromClient("accept", (player, from) => {
  const host = toPlayerId(from);
  if (!host || !limit.allow(player, GetGameTimer())) return;
  if (!invites.accept(host, player, GetGameTimer()) || !DoesPlayerExist(String(host))) return;
  const [x, y, z] = GetEntityCoords(GetPlayerPed(String(host)));
  toClient("meet", player, x, y, z, GetPlayerName(String(host)), config.blipSeconds);
  toClient("notice", host, "coming", GetPlayerName(String(player)));
});
fromClient("ready", (player) => toClient("setup", player, config.command));
on("playerDropped", () => {
  invites.forget(source);
  limit.forget(source);
});
