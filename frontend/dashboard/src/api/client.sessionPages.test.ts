import { describe, expect, it, vi } from "vitest";
import { ApiError, createViewerClient } from "./client";

const sessionId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const credential = "vs_viewer_credential_abcdefghijklmnopqrst";

function mockFetch(status: number, body: unknown) {
  return vi.fn(async () =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  ) as typeof fetch;
}

describe("GET /capabilities malformed responses (Task E)", () => {
  it("rejects capabilities without object_detection block", async () => {
    const fetchImpl = mockFetch(200, {
      frame_ingestion_enabled: false,
      media_streaming_enabled: false,
      answer_provider: "mock",
      answer_languages: ["en"],
    });
    const client = createViewerClient({
      baseUrl: "http://localhost:8000/api/v1/",
      sessionId,
      credential,
      fetchImpl,
    });
    await expect(client.getCapabilities()).rejects.toBeInstanceOf(ApiError);
  });
});

describe("GET /capabilities certification fields (Task 54)", () => {
  it("parses answer_language_certification from capabilities", async () => {
    const fetchImpl = vi.fn(async () =>
      new Response(
        JSON.stringify({
          frame_ingestion_enabled: false,
          media_streaming_enabled: false,
          answer_provider: "mock",
          answer_languages: ["en"],
          answer_language_certification: {
            en: "certified",
            ar: "not_certified_pending_tasks_21_33_34_47",
          },
          decoder: { provider: "pillow", state: "not_loaded" },
          object_detection: { provider: "none", state: "not_configured", reason: null },
          ocr: { provider: "none", state: "not_configured", reason: null },
          speech_to_text: { provider: "none", state: "not_configured", reason: null },
          text_to_speech: { provider: "none", state: "not_configured", reason: null },
          note: "test",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    ) as typeof fetch;
    const client = createViewerClient({
      baseUrl: "http://localhost:8000/api/v1/",
      sessionId,
      credential,
      fetchImpl,
    });
    const caps = await client.getCapabilities();
    expect(caps.answer_language_certification?.en).toBe("certified");
    expect(caps.answer_language_certification?.ar).toContain("not_certified");
  });
});

describe("createViewerClient frames/history (Task 32)", () => {
  it("GET /frames success with session_id query and bearer", async () => {
    const fetchImpl = mockFetch(200, {
      session_id: sessionId,
      frames: [
        {
          frame_id: "f1",
          captured_at: "2026-11-01T00:00:00Z",
          ocr_preview: ["EXIT"],
          detection_preview: ["door"],
          quality_score: 0.8,
        },
      ],
      next_cursor: null,
    });
    const client = createViewerClient({
      baseUrl: "http://localhost:8000/api/v1/",
      sessionId,
      credential,
      fetchImpl,
    });
    const page = await client.listFrames();
    expect(page.frames).toHaveLength(1);
    const [url, init] = fetchImpl.mock.calls[0] as [URL | string, RequestInit];
    const href = typeof url === "string" ? url : url.href;
    expect(href).toContain("frames");
    expect(href).toContain(`session_id=${sessionId}`);
    expect(init.headers).toMatchObject({ Authorization: `Bearer ${credential}` });
  });

  it("GET /history success", async () => {
    const fetchImpl = mockFetch(200, {
      session_id: sessionId,
      items: [
        {
          answer_id: "a1",
          session_id: sessionId,
          question_text: "Q",
          answer_text: "A",
          language: "en",
          uncertainty: { level: "high", reason_code: null, message: "unsure" },
          evidence_refs: [],
          created_at: "2026-11-01T00:00:00Z",
        },
      ],
      next_cursor: null,
    });
    const client = createViewerClient({
      baseUrl: "http://localhost:8000/api/v1/",
      sessionId,
      credential,
      fetchImpl,
    });
    const page = await client.listHistory();
    expect(page.items[0]?.answer_text).toBe("A");
  });

  it("rejects frames page for another session_id", async () => {
    const fetchImpl = mockFetch(200, {
      session_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
      frames: [],
      next_cursor: null,
    });
    const client = createViewerClient({
      baseUrl: "http://localhost:8000/api/v1/",
      sessionId,
      credential,
      fetchImpl,
    });
    await expect(client.listFrames()).rejects.toBeInstanceOf(ApiError);
  });

  it("maps 401 to unauthorized", async () => {
    const fetchImpl = mockFetch(401, { error: "unauthorized" });
    const client = createViewerClient({
      baseUrl: "http://localhost:8000/api/v1/",
      sessionId,
      credential,
      fetchImpl,
    });
    await expect(client.listHistory()).rejects.toMatchObject({ kind: "unauthorized" });
  });

  it("uses configurable base URL resolution", async () => {
    const fetchImpl = mockFetch(200, { session_id: sessionId, frames: [], next_cursor: null });
    const client = createViewerClient({
      baseUrl: "https://viewsense.lan:8000/api/v1",
      sessionId,
      credential,
      fetchImpl,
    });
    await client.listFrames();
    const [url] = fetchImpl.mock.calls[0] as [URL | string];
    const href = typeof url === "string" ? url : url.href;
    expect(href.startsWith("https://viewsense.lan:8000/api/v1/")).toBe(true);
  });
});

describe("proactive warnings", () => {
  it("loads the session-scoped warning timeline with viewer auth", async () => {
    const fetchImpl = mockFetch(200, {
      session_id: sessionId,
      enabled: true,
      alerts: [
        {
          event_id: "e1",
          seq: 1,
          session_id: sessionId,
          timestamp: "2026-11-21T00:00:00Z",
          alert_type: "sign",
          message: "Sign: EXIT",
          frame_id: "f1",
          confidence: 0.95,
          announce: true,
        },
      ],
      next_after_seq: 1,
    });
    const client = createViewerClient({
      baseUrl: "http://localhost:8000/api/v1/",
      sessionId,
      credential,
      fetchImpl,
    });

    const page = await client.listAlerts();
    expect(page.alerts[0]?.message).toBe("Sign: EXIT");
    const [url, init] = fetchImpl.mock.calls[0] as [URL | string, RequestInit];
    expect(String(url)).toContain(`/sessions/${sessionId}/alerts`);
    expect(init.headers).toMatchObject({ Authorization: `Bearer ${credential}` });
  });
});

describe("semantic frame search", () => {
  it("posts a bounded query with viewer auth and checks session isolation", async () => {
    const fetchImpl = mockFetch(200, {
      session_id: sessionId,
      matches: [
        {
          observation_id: "f1",
          captured_at: "2026-11-21T12:00:00Z",
          objects: ["door"],
          text: ["EXIT"],
          similarity: 0.82,
        },
      ],
    });
    const client = createViewerClient({
      baseUrl: "http://localhost:8000/api/v1/",
      sessionId,
      credential,
      fetchImpl,
    });

    const result = await client.searchFramesByMeaning(" exit door ", 50);
    expect(result.matches[0]?.similarity).toBe(0.82);
    const [url, init] = fetchImpl.mock.calls[0] as [URL | string, RequestInit];
    expect(String(url)).toContain(`/sessions/${sessionId}/semantic-search`);
    expect(init.method).toBe("POST");
    expect(init.headers).toMatchObject({ Authorization: `Bearer ${credential}` });
    expect(JSON.parse(String(init.body))).toEqual({ text: "exit door", limit: 20 });
  });
});
