import type texts from '../../locales/en.json';

export type TextKey = keyof typeof texts;

/** Every network event of this resource with its values. Both sides are checked against this list. */
export interface ToClient {
  invite: [from: number, name: string, seconds: number];
  meet: [x: number, y: number, z: number, name: string, seconds: number];
  notice: [text: TextKey, ...values: string[]];
  setup: [command: string];
}

export interface ToServer {
  accept: [from: number];
  ready: [];
}

/** Event names are global on a server: the resource name in front keeps them apart. */
export function eventName(name: string): string {
  return `${GetCurrentResourceName()}:${name}`;
}
