import { describe, expect, it, vi } from "vitest";
import {
  ensureDashboardLiveKitRole,
  fetchLiveKitViewerToken,
  parseLiveKitTokenResponse,
} from "./viewerToken";

describe("parseLiveKitTokenResponse", () => {
  it("maps snake_case fields", () => {
    const bundle = parseLiveKitTokenResponse({
      token: "jwt",
      room_name: "assist-abc",
      livekit_url: "ws://127.0.0.1:7880",
      expires_at: "2026-01-01T00:00:00Z",
    });
    expect(bundle).toEqual({
      token: "jwt",
      roomName: "assist-abc",
      livekitUrl: "ws://127.0.0.1:7880",
      expiresAt: "2026-01-01T00:00:00Z",
    });
  });

  it("rejects malformed bodies", () => {
    expect(() => parseLiveKitTokenResponse({ token: 1 })).toThrow("invalid_response");
  });
});

describe("fetchLiveKitViewerToken", () => {
  it("POSTs viewer role with bearer and session id", async () => {
    const fetchImpl = vi.fn(async () =>
      new Response(
        JSON.stringify({
          token: "jwt",
          room_name: "assist-1",
          livekit_url: "ws://livekit.test",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );

    const bundle = await fetchLiveKitViewerToken({
      apiBase: "http://localhost:8000/api/v1/",
      sessionId: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      viewerBearer: "vs_viewer_credential_abcdefghijklmnopqrst",
      role: "viewer",
      fetchImpl: fetchImpl as typeof fetch,
    });

    expect(bundle.token).toBe("jwt");
    expect(fetchImpl).toHaveBeenCalledOnce();
    const [url, init] = fetchImpl.mock.calls[0] as [URL, RequestInit];
    expect(String(url)).toContain("/livekit/token");
    expect(init.method).toBe("POST");
    expect(init.headers).toMatchObject({
      Authorization: "Bearer vs_viewer_credential_abcdefghijklmnopqrst",
    });
    expect(JSON.parse(String(init.body))).toEqual({
      session_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      role: "viewer",
    });
  });

  it("rejects publisher role before any network call", () => {
    expect(() => ensureDashboardLiveKitRole("publisher")).toThrow("role_not_permitted");
  });
});
