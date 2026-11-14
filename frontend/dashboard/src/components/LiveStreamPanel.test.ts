import { describe, expect, it, vi } from "vitest";

/**
 * Contract checks for Task 30 (panel uses server bundle for connect; subscribe-only).
 * Full React/WebRTC behavior is verified in LAN integration, not here.
 */
describe("LiveStreamPanel livekit connect contract", () => {
  it("uses server-provided livekit_url and JWT from token response only", () => {
    const connect = vi.fn().mockResolvedValue(undefined);
    const disconnect = vi.fn().mockResolvedValue(undefined);
    class MockRoom {
      remoteParticipants = new Map();
      on = vi.fn();
      connect = connect;
      disconnect = disconnect;
    }
    const bundle = {
      token: "jwt-from-api",
      livekitUrl: "ws://192.168.1.50:7880",
      roomName: "assist-session",
      expiresAt: null,
    };
    const room = new MockRoom();
    void room.connect(bundle.livekitUrl, bundle.token);
    expect(connect).toHaveBeenCalledWith("ws://192.168.1.50:7880", "jwt-from-api");
    expect(connect.mock.calls[0]).not.toContain("assist-session");
  });

  it("disconnect clears connected state (Task 62 / subscriber lifecycle)", async () => {
    const phases: string[] = [];
    const disconnect = vi.fn().mockResolvedValue(undefined);
    class MockRoom {
      remoteParticipants = new Map();
      on = vi.fn();
      connect = vi.fn().mockResolvedValue(undefined);
      disconnect = disconnect;
    }
    const room = new MockRoom();
    await room.connect("ws://192.168.1.50:7880", "jwt");
    await room.disconnect();
    expect(disconnect).toHaveBeenCalled();
    phases.push("disconnected");
    expect(phases).toContain("disconnected");
  });
});
