/** In-memory dedupe for reconnect/replay bursts (Task 37). */

const DEFAULT_MAX = 256;

export class SessionEventDedupe {
  private readonly keys = new Set<string>();
  private readonly order: string[] = [];

  constructor(private readonly maxSize = DEFAULT_MAX) {}

  accept(dedupeKey: string): boolean {
    if (this.keys.has(dedupeKey)) return false;
    this.keys.add(dedupeKey);
    this.order.push(dedupeKey);
    while (this.order.length > this.maxSize) {
      const old = this.order.shift();
      if (old) this.keys.delete(old);
    }
    return true;
  }

  reset(): void {
    this.keys.clear();
    this.order.length = 0;
  }
}
