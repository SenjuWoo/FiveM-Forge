/** A player id a client or a command sent, or undefined when it cannot be one. */
export function toPlayerId(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 65535 ? value : undefined;
}

/** Lets a player do something `burst` times at once and `perSecond` times a second after that. */
export class RateLimit {
  readonly #perSecond: number;
  readonly #burst: number;
  readonly #players = new Map<number, { left: number; at: number }>();

  constructor(perSecond: number, burst: number) {
    this.#perSecond = perSecond;
    this.#burst = burst;
  }

  allow(player: number, now: number): boolean {
    const last = this.#players.get(player) ?? { left: this.#burst, at: now };
    const left = Math.min(this.#burst, last.left + ((now - last.at) / 1000) * this.#perSecond);
    this.#players.set(player, { left: left >= 1 ? left - 1 : left, at: now });
    return left >= 1;
  }

  forget(player: number): void {
    this.#players.delete(player);
  }
}
