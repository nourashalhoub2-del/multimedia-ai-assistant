/**
 * LiveKit client scaffold (Task 14 / M3-03). No real room connection is attempted
 * until token issuance and MEDIA_STREAMING_ENABLED are verified on device.
 */

export type LiveKitParticipantRole = 'owner' | 'viewer' | 'operator';

export type LiveKitConnectionState =
  | 'idle'
  | 'fetching_token'
  | 'connecting'
  | 'connected'
  | 'disconnected'
  | 'error';

export interface LiveKitSessionConfig {
  apiBaseUrl: string;
  sessionId: string;
  role: LiveKitParticipantRole;
  /** Owner session bearer used for POST /livekit/token */
  sessionBearer: string;
}

export interface LiveKitSessionSnapshot {
  state: LiveKitConnectionState;
  roomName: string | null;
  serverUrl: string | null;
  lastError: string | null;
}

export interface LiveKitTokenResponse {
  token: string;
  url: string;
  room_name: string;
}

/**
 * Minimal publisher/subscriber boundary for future React Native integration.
 * Implementations must not log tokens or join rooms without explicit user action.
 */
export interface LiveKitRoomHandle {
  connect(): Promise<void>;
  disconnect(): Promise<void>;
  publishData(payload: Uint8Array, reliable?: boolean): Promise<void>;
  readonly snapshot: LiveKitSessionSnapshot;
}

export async function fetchLiveKitToken(
  config: LiveKitSessionConfig,
): Promise<LiveKitTokenResponse> {
  const response = await fetch(
    `${config.apiBaseUrl.replace(/\/$/, '')}/api/v1/sessions/${config.sessionId}/livekit/token`,
    {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${config.sessionBearer}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ role: config.role }),
    },
  );
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as { message?: string };
    throw new Error(body.message ?? `LiveKit token request failed (${response.status})`);
  }
  return (await response.json()) as LiveKitTokenResponse;
}

/** Placeholder room handle — connect/publish throw until native SDK wiring exists. */
export function createUnverifiedLiveKitRoom(
  token: LiveKitTokenResponse,
): LiveKitRoomHandle {
  const snapshot: LiveKitSessionSnapshot = {
    state: 'idle',
    roomName: token.room_name,
    serverUrl: token.url,
    lastError: null,
  };
  return {
    get snapshot() {
      return snapshot;
    },
    async connect() {
      snapshot.state = 'error';
      snapshot.lastError =
        'LiveKit native connect is not implemented in this build (scaffold only).';
      throw new Error(snapshot.lastError);
    },
    async disconnect() {
      snapshot.state = 'disconnected';
    },
    async publishData() {
      throw new Error('LiveKit data publish is not implemented (scaffold only).');
    },
  };
}
