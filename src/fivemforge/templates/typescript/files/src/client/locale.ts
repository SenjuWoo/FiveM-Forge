import type { TextKey } from '../shared/events.ts';

function read(language: string): Partial<Record<TextKey, string>> {
  const text = LoadResourceFile(GetCurrentResourceName(), `locales/${language}.json`);
  return text ? JSON.parse(text) : {};
}

/** The language of the server: `setr ox:locale de` in server.cfg. What is missing there stays English. */
const texts = { ...read('en'), ...read(GetConvar('ox:locale', 'en')) };

export function t(key: TextKey, ...values: string[]): string {
  let next = 0;
  return (texts[key] ?? key).replace(/%s/g, () => values[next++] ?? '');
}
