/** Open requests. No natives in here, so `npm test` can prove every rule. */
export class Invites {
  readonly #milliseconds: number;
  readonly #open = new Map<string, number>(); // "from>to" -> game time at which it ends

  constructor(seconds: number) {
    this.#milliseconds = seconds * 1000;
  }

  /** False while the same request is still open. */
  send(from: number, to: number, now: number): boolean {
    const key = `${from}>${to}`;
    if ((this.#open.get(key) ?? 0) > now) return false;
    this.#open.set(key, now + this.#milliseconds);
    return true;
  }

  /** True once for a request that is still open. */
  accept(from: number, to: number, now: number): boolean {
    const key = `${from}>${to}`;
    const until = this.#open.get(key) ?? 0;
    this.#open.delete(key);
    return until > now;
  }

  forget(player: number): void {
    for (const key of this.#open.keys()) {
      if (key.split('>').includes(String(player))) this.#open.delete(key);
    }
  }
}
