import { eventName, type ToClient, type ToServer } from '../shared/events.ts';

export function toClient<K extends keyof ToClient>(name: K, player: number, ...values: ToClient[K]): void {
  emitNet(eventName(name), player, ...values);
}

/** Anybody can send anything under any name, so the values arrive as `unknown` and have to be checked. */
export function fromClient(name: keyof ToServer, handler: (player: number, ...values: unknown[]) => void): void {
  onNet(eventName(name), (...values: unknown[]) => handler(source, ...values)); // `source` is only right until the first await
}
