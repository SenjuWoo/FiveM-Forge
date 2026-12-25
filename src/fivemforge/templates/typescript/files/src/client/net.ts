import { eventName, type ToClient, type ToServer } from '../shared/events.ts';

export function toServer<K extends keyof ToServer>(name: K, ...values: ToServer[K]): void {
  emitNet(eventName(name), ...values);
}

export function fromServer<K extends keyof ToClient>(name: K, handler: (...values: ToClient[K]) => void): void {
  onNet(eventName(name), handler);
}
