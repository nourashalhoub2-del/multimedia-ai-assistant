/**
 * Dashboard LiveKit token fetch (Task 30). Viewer credentials may request
 * `viewer` or `operator` roles only — never `publisher`.
 */

export type LiveKitViewerRole = "viewer" | "operator";

/** Dashboard clients must never request publisher tokens (before any HTTP). */
export function ensureDashboardLiveKitRole(role: string): LiveKitViewerRole {
  if (role === "publisher" || (role !== "viewer" && role !== "operator")) {
    throw new Error("role_not_permitted");
  }
  return role;
}

export interface LiveKitTokenBundle {
  token: string;
  roomName: string;
  livekitUrl: string;
  expiresAt: string | null;
}

export function parseLiveKitTokenResponse(body: unknown): LiveKitTokenBundle {
  if (typeof body !== "object" || body === null) throw new Error("invalid_response");
  const record = body as Record<string, unknown>;
  const token = record.token;
  const roomName = record.room_name;
  const livekitUrl = record.livekit_url;
  if (typeof token !== "string" || typeof roomName !== "string" || typeof livekitUrl !== "string") {
    throw new Error("invalid_response");
  }
  const expiresAt = typeof record.expires_at === "string" ? record.expires_at : null;
  return { token, roomName, livekitUrl, expiresAt };
}

export async function fetchLiveKitViewerToken(options: {
  apiBase: string;
  sessionId: string;
  viewerBearer: string;
  role: LiveKitViewerRole;
  fetchImpl?: typeof fetch;
  signal?: AbortSignal;
}): Promise<LiveKitTokenBundle> {
  const role = ensureDashboardLiveKitRole(options.role);
  const url = new URL("livekit/token", options.apiBase);
  const doFetch = options.fetchImpl ?? fetch.bind(globalThis);
  const response = await doFetch(url, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${options.viewerBearer}`,
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ session_id: options.sessionId, role }),
    credentials: "omit",
    cache: "no-store",
    referrerPolicy: "no-referrer",
    signal: options.signal,
  });
  if (!response.ok) {
    throw new Error(`token_http_${response.status}`);
  }
  const body: unknown = await response.json();
  return parseLiveKitTokenResponse(body);
}
