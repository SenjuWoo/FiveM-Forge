import { parseConfig } from './config.ts';
import { RateLimit, toPlayerId } from './guard.ts';
import { Invites } from './invites.ts';
import { fromClient, toClient } from './net.ts';

const config = parseConfig(LoadResourceFile(GetCurrentResourceName(), 'config.json'));
const invites = new Invites(config.inviteSeconds);
const limit = new RateLimit(0.5, 3);

RegisterCommand(config.command, (player: number, args: string[]) => {
  if (player === 0) return; // the server console has no place to meet at
  if (!limit.allow(player, GetGameTimer())) return toClient('notice', player, 'slow_down');

  const target = toPlayerId(Number(args[0]));
  if (!target || target === player || !DoesPlayerExist(String(target))) return toClient('notice', player, 'nobody');
  if (!invites.send(player, target, GetGameTimer())) return toClient('notice', player, 'pending');

  toClient('invite', target, player, GetPlayerName(String(player)), config.inviteSeconds);
  toClient('notice', player, 'sent');
}, false);

fromClient('accept', (player, from) => {
  const host = toPlayerId(from);
  if (!host || !limit.allow(player, GetGameTimer())) return;
  if (!invites.accept(host, player, GetGameTimer()) || !DoesPlayerExist(String(host))) return;

  // The position is read here and only after both agreed: no client can ask for the place of somebody else.
  const [x, y, z] = GetEntityCoords(GetPlayerPed(String(host))) as [number, number, number];
  toClient('meet', player, x, y, z, GetPlayerName(String(host)), config.blipSeconds);
  toClient('notice', host, 'coming', GetPlayerName(String(player)));
});

fromClient('ready', (player) => toClient('setup', player, config.command));

on('playerDropped', () => {
  invites.forget(source);
  limit.forget(source);
});
