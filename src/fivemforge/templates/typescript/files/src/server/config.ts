export interface Config {
  command: string;
  inviteSeconds: number;
  blipSeconds: number;
}

/** Reads config.json and says exactly what is wrong with it, instead of failing somewhere later. */
export function parseConfig(text: string | null): Config {
  if (!text) throw new Error('config.json is missing');

  const raw = JSON.parse(text) as Partial<Record<keyof Config, unknown>>;
  const seconds = (key: 'inviteSeconds' | 'blipSeconds'): number => {
    const value = raw[key];
    if (typeof value !== 'number' || !(value >= 5 && value <= 3600)) throw new Error(`config.json: ${key} must be a number from 5 to 3600`);
    return value;
  };
  if (typeof raw.command !== 'string' || !/^[a-z0-9_]+$/.test(raw.command)) {
    throw new Error('config.json: command must be a word in lower case');
  }
  return { command: raw.command, inviteSeconds: seconds('inviteSeconds'), blipSeconds: seconds('blipSeconds') };
}
