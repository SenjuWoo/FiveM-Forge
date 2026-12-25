import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import vm from 'node:vm';

type Handler = (...values: unknown[]) => void;
export interface Sent { name: string; to: number; values: unknown[] }

const ROOT = join(import.meta.dirname, '..');

/** The part of FXServer that dist/server.js uses. A native that is missing here fails the test by its name. */
export class FxServer {
  now = 1000;
  sent: Sent[] = [];
  readonly players = new Map<number, { name: string; coords: [number, number, number] }>();
  readonly #commands = new Map<string, Handler>();
  readonly #events = new Map<string, Handler>();
  readonly #netEvents = new Map<string, Handler>();
  readonly #global: vm.Context;

  constructor(files: Record<string, string> = {}) {
    this.#global = vm.createContext({
      console,
      on: (name: string, handler: Handler) => this.#events.set(name, handler),
      onNet: (name: string, handler: Handler) => this.#netEvents.set(name, handler),
      emitNet: (name: string, to: number, ...values: unknown[]) => this.sent.push({ name, to, values: structuredClone(values) }),
      RegisterCommand: (name: string, handler: Handler) => this.#commands.set(name, handler),
      GetCurrentResourceName: () => 'demo',
      LoadResourceFile: (_: string, file: string) => files[file] ?? readFileSync(join(ROOT, file), 'utf8'),
      GetGameTimer: () => this.now,
      DoesPlayerExist: (id: string) => this.players.has(Number(id)),
      GetPlayerName: (id: string) => this.players.get(Number(id))?.name ?? null,
      GetPlayerPed: (id: string) => (this.players.has(Number(id)) ? Number(id) + 1000 : 0),
      GetEntityCoords: (ped: number) => this.players.get(ped - 1000)?.coords ?? [0, 0, 0],
    });
    vm.runInContext(readFileSync(join(ROOT, 'dist/server.js'), 'utf8'), this.#global, { filename: 'dist/server.js' });
  }

  join(id: number, name: string, coords: [number, number, number] = [0, 0, 0]): void {
    this.players.set(id, { name, coords });
  }

  command(player: number, name: string, ...args: string[]): void {
    this.#commands.get(name)?.(player, args, [name, ...args].join(' '));
  }

  /** What a client sends, honest or not. */
  receive(player: number, name: string, ...values: unknown[]): void {
    const handler = this.#netEvents.get(`demo:${name}`);
    if (!handler) throw new Error(`no net event ${name}`);
    this.#as(player, () => handler(...values));
  }

  drop(player: number): void {
    this.players.delete(player);
    this.#as(player, () => this.#events.get('playerDropped')?.('Exiting'));
  }

  /** Values of the messages a player got under a name. */
  got(player: number, name: string): unknown[][] {
    return this.sent.filter((e) => e.to === player && e.name === `demo:${name}`).map((e) => e.values);
  }

  #as(player: number, run: () => void): void {
    this.#global.source = player;
    run();
    this.#global.source = undefined;
  }
}
