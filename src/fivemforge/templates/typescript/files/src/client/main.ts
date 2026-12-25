import { t } from './locale.ts';
import { fromServer, toServer } from './net.ts';

const ACCEPT = `${GetCurrentResourceName()}_accept`;

let host: number | undefined; // who asked last
let hostUntil = 0;
let blip: number | undefined;
let blipTimer: CitizenTimer | undefined;
let command: string | undefined;

function notify(text: string): void {
  BeginTextCommandThefeedPost('STRING');
  AddTextComponentSubstringPlayerName(text);
  EndTextCommandThefeedPostTicker(false, true);
}

function removeBlip(): void {
  if (blipTimer) clearTimeout(blipTimer);
  if (blip !== undefined) RemoveBlip(blip);
  blip = blipTimer = undefined;
}

/** How the game writes the key a player chose for a command. */
function keyOf(name: string): string {
  return `~INPUT_${(GetHashKey(name) >>> 0).toString(16).toUpperCase().padStart(8, '0')}~`;
}

RegisterCommand(`+${ACCEPT}`, () => {
  if (host === undefined || GetGameTimer() > hostUntil) return;
  toServer('accept', host);
  host = undefined;
}, false);
RegisterCommand(`-${ACCEPT}`, () => {}, false);
RegisterKeyMapping(`+${ACCEPT}`, t('accept_key'), 'keyboard', 'Y');

fromServer('invite', (from, name, seconds) => {
  host = from;
  hostUntil = GetGameTimer() + seconds * 1000;
  BeginTextCommandDisplayHelp('STRING');
  AddTextComponentSubstringPlayerName(t('invited', name, keyOf(`+${ACCEPT}`)));
  EndTextCommandDisplayHelp(0, false, true, 8000);
});

fromServer('meet', (x, y, z, name, seconds) => {
  removeBlip();
  blip = AddBlipForCoord(x, y, z);
  SetBlipSprite(blip, 280);
  SetBlipColour(blip, 5);
  SetBlipRoute(blip, true);
  BeginTextCommandSetBlipName('STRING');
  AddTextComponentSubstringPlayerName(name);
  EndTextCommandSetBlipName(blip);
  blipTimer = setTimeout(removeBlip, seconds * 1000);
  notify(t('marked', name));
});

fromServer('notice', (text, ...values) => notify(t(text, ...values)));

fromServer('setup', (name) => {
  command = name;
  emit('chat:addSuggestion', `/${name}`, t('command_help'), [{ name: 'id', help: t('command_id') }]);
});

on('onResourceStop', (resource: string) => {
  if (resource !== GetCurrentResourceName()) return;
  removeBlip();
  if (command) emit('chat:removeSuggestion', `/${command}`);
});

toServer('ready');
