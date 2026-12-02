import { ApiError, type ApiErrorKind, type ViewerClient } from "../api/client";
import { MIN_SESSION_POLL_MS } from "./sessionData";

export interface StoredImageState {
  url: string | null;
  status: "loading" | "refreshing" | "available" | "unavailable" | "expired" | "unauthorized";
  expanded: boolean;
}

export function storedImageStatusText(status: StoredImageState["status"]): string {
  switch (status) {
    case "loading": return "Checking image…";
    case "refreshing": return "Rechecking image…";
    case "expired": return "Image expired";
    case "unauthorized": return "Image access denied";
    case "available": return "Image available";
    default: return "Image unavailable";
  }
}

/** Renew early, but never display pixels past five seconds from the authorizing request. */
export class StoredImageLease {
  private state: StoredImageState = { url: null, status: "loading", expanded: false };
  private listeners = new Set<() => void>();
  private controller: AbortController | null = null;
  private refreshTimer: ReturnType<typeof setTimeout> | undefined;
  private expiryTimer: ReturnType<typeof setTimeout> | undefined;
  private privacyTimer: ReturnType<typeof setTimeout> | undefined;
  private pixels: Uint8Array | null = null;
  private generation = 0;
  private active = false;
  private validUntil = 0;
  private readonly deadline: number;

  constructor(
    private readonly client: Pick<ViewerClient, "getStoredImage">,
    private readonly observationId: string,
    private readonly capturedAt: string,
    sessionExpiresAt: string,
    private readonly enabled: boolean,
    private readonly onAuthError: (kind: ApiErrorKind) => void,
  ) {
    this.deadline = Math.min(Date.parse(capturedAt) + 180_000, Date.parse(sessionExpiresAt));
  }

  snapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };

  private update(next: StoredImageState) {
    const previous = this.state.url;
    this.state = next;
    if (!next.url) this.pixels = null;
    if (previous && previous !== next.url) URL.revokeObjectURL(previous);
    this.listeners.forEach((listener) => listener());
  }

  expand = () => {
    if (this.active && this.state.url && Date.now() < Math.min(this.deadline, this.validUntil)) {
      this.update({ ...this.state, expanded: true });
    }
  };
  collapse = () => this.update({ ...this.state, expanded: false });
  discard = () => {
    clearTimeout(this.privacyTimer);
    this.validUntil = 0;
    this.update({ url: null, status: "unavailable", expanded: false });
  };

  start = () => {
    if (this.active) return; // duplicate pageshow/visibility events must not restart a valid lease
    this.stop();
    if (!this.enabled || !Number.isFinite(this.deadline)) return;
    if (this.deadline <= Date.now()) { this.end("expired"); return; }
    this.active = true;
    this.expiryTimer = setTimeout(() => this.end("expired"), this.deadline - Date.now());
    void this.refresh();
  };

  private end(status: StoredImageState["status"]) {
    this.active = false;
    this.generation += 1;
    this.controller?.abort();
    this.controller = null;
    clearTimeout(this.refreshTimer);
    clearTimeout(this.expiryTimer);
    clearTimeout(this.privacyTimer);
    this.validUntil = 0;
    this.update({ url: null, status, expanded: false });
  }

  stop = () => this.end("unavailable");

  private async refresh() {
    if (!this.active) return;
    if (Date.now() >= this.deadline) { this.end("expired"); return; }
    const generation = ++this.generation;
    this.controller?.abort();
    const controller = new AbortController();
    this.controller = controller;
    const requestedAt = Date.now();
    const nextDeadline = Math.min(this.deadline, requestedAt + MIN_SESSION_POLL_MS);
    if (this.state.url && Date.now() >= this.validUntil) this.discard();
    this.update({ ...this.state, status: this.state.url ? "refreshing" : "loading" });
    // Overlap authenticated renewal with the existing lease; no grace after its hard deadline.
    this.refreshTimer = setTimeout(() => void this.refresh(), MIN_SESSION_POLL_MS - 1000);
    const current = () => this.active && generation === this.generation && !controller.signal.aborted;
    try {
      const blob = await this.client.getStoredImage(this.observationId, controller.signal, this.capturedAt);
      if (!current()) return;
      if (Date.now() >= this.deadline) { this.end("expired"); return; }
      if (!blob) { this.discard(); return; }
      const pixels = new Uint8Array(await blob.arrayBuffer());
      if (!current()) return;
      if (Date.now() >= this.deadline) { this.end("expired"); return; }
      if (Date.now() >= nextDeadline) { this.discard(); return; }
      const unchanged = this.state.url && this.pixels?.length === pixels.length
        && pixels.every((value, index) => this.pixels![index] === value);
      const url = unchanged ? this.state.url! : URL.createObjectURL(blob);
      this.pixels = pixels;
      this.validUntil = nextDeadline;
      clearTimeout(this.privacyTimer);
      this.privacyTimer = setTimeout(() => {
        this.update({ url: null, status: "loading", expanded: false });
      }, nextDeadline - Date.now());
      this.update({ url, status: "available", expanded: this.state.expanded });
    } catch (caught) {
      if (!current()) return;
      if (Date.now() >= this.deadline) { this.end("expired"); return; }
      if (caught instanceof ApiError && (caught.kind === "unauthorized" || caught.kind === "forbidden")) {
        this.end("unauthorized");
        this.onAuthError(caught.kind);
      } else {
        this.discard(); // network/service/decoder failures never retain previously authorized pixels
      }
    }
  }
}
