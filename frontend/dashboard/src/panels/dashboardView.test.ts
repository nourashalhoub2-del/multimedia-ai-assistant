import { describe, expect, it } from "vitest";
import type { Capabilities, Observation, Session } from "../api/client";
import {
  analysisStepNote,
  connectionStatus,
  groupTimelineRows, retainTimelineRowKeys, storedTimelineItems,
  liveOffReason,
  metricLines,
  pickNewerObservation,
  qualityText,
  rowTitle,
  summarizeObservation,
} from "./dashboardView";

const box = { x_min: 0.1, y_min: 0.1, x_max: 0.2, y_max: 0.2 };

it("qualifies opt-in mild blur without hiding severe blur or exposure warnings", () => {
  expect(qualityText(["image_blurry"])).toBe("Blurry");
  expect(qualityText(["image_blurry", "image_mild_blur"])).toBe("Mild blur (some details may be unclear)");
  expect(qualityText(["image_too_dark", "image_blurry", "image_mild_blur"]))
    .toBe("Too dark, Mild blur (some details may be unclear)");
});

function obs(id: string, at: string, extra: Partial<Observation> = {}): Observation {
  return {
    observation_id: id,
    captured_at: at,
    detections: [],
    ocr_lines: [],
    quality_score: null,
    quality_issues: [],
    detection: { provider: "yolo", model_version: "11n", status: "ok" },
    ocr: { provider: "paddleocr", model_version: null, status: "skipped", issue: "cadence_5s" },
    ...extra,
  };
}

function session(extra: Partial<Session> = {}): Session {
  return {
    session_id: "11111111-1111-4111-8111-111111111111",
    status: "active",
    room_name: "r",
    created_at: "2026-11-20T10:00:00Z",
    expires_at: "2026-11-20T11:00:00Z",
    ended_at: null,
    consent: {
      policy_version: "1",
      camera: true,
      microphone: false,
      live_stream: true,
      media_persistence: false,
      recorded_at: "2026-11-20T10:00:00Z",
    },
    ...extra,
  };
}

describe("analysis step notes", () => {
  it("shows the OCR cadence skip in grey, not as an error", () => {
    expect(analysisStepNote({ provider: "paddleocr", model_version: null, status: "skipped", issue: "cadence_5s" }, "Text"))
      .toEqual({ text: "Text: skipped (read every 5 s)", tone: "muted" });
  });
  it("marks only failures as errors", () => {
    expect(analysisStepNote({ provider: "yolo", model_version: null, status: "failed", issue: "decode_error" }, "Objects"))
      .toEqual({ text: "Objects: analysis failed (decode error)", tone: "error" });
    expect(analysisStepNote({ provider: "paddleocr", model_version: null, status: "unavailable" }, "Text")?.tone).toBe("muted");
    expect(analysisStepNote({ provider: "yolo", model_version: null, status: "ok" }, "Objects")).toBeNull();
    expect(analysisStepNote(null, "Objects")).toBeNull();
  });
});

describe("timeline grouping", () => {
  it("collapses consecutive identical 'no objects' rows into one row with a count", () => {
    const rows = groupTimelineRows([
      obs("a", "2026-11-20T10:00:04Z"),
      obs("b", "2026-11-20T10:00:03Z"),
      obs("c", "2026-11-20T10:00:02Z"),
      obs("d", "2026-11-20T10:00:01Z", { detections: [{ label: "chair", confidence: 0.9, bbox: box }] }),
      obs("e", "2026-11-20T10:00:00Z"),
    ]);
    expect(rows.map(rowTitle)).toEqual(["No objects (×3)", "chair", "No objects"]);
    expect(rows[0].observations.map((o) => o.observation_id)).toEqual(["a", "b", "c"]);
    expect(rows[0].key).toBe("a");
  });

  it("does not merge rows whose text or notes differ", () => {
    const rows = groupTimelineRows([
      obs("a", "2026-11-20T10:00:02Z"),
      obs("b", "2026-11-20T10:00:01Z", {
        ocr: { provider: "paddleocr", model_version: null, status: "ok" },
        ocr_lines: [{ text: "EXIT", confidence: 0.99, language: "en", bbox: box }],
      }),
      obs("c", "2026-11-20T10:00:00Z", { ocr: { provider: "paddleocr", model_version: null, status: "ok" } }),
    ]);
    expect(rows).toHaveLength(3);
    expect(rows[1].summary.text).toEqual(["EXIT"]);
  });

  it("summarises repeated labels with a count", () => {
    const s = summarizeObservation(obs("a", "2026-11-20T10:00:00Z", {
      detections: [
        { label: "chair", confidence: 0.9, bbox: box },
        { label: "chair", confidence: 0.8, bbox: box },
        { label: "door", confidence: 0.7, bbox: box },
      ],
      quality_issues: ["image_blurry"],
    }));
    expect(s.objects).toBe("chair ×2, door");
    expect(s.quality).toBe("Blurry");
    expect(summarizeObservation(obs("b", "x", { detection: null })).objects).toBe("Objects not analysed");
  });
});

describe("latest observation", () => {
  it("keeps the most recently captured observation", () => {
    const older = obs("a", "2026-11-20T10:00:00Z");
    const newer = obs("b", "2026-11-20T10:00:05Z");
    expect(pickNewerObservation(null, older)).toBe(older);
    expect(pickNewerObservation(older, newer)).toBe(newer);
    expect(pickNewerObservation(newer, older)).toBe(newer);
    expect(pickNewerObservation(newer, null)).toBe(newer);
  });
});

describe("header status and live state", () => {
  it("labels the connection", () => {
    expect(connectionStatus({ connected: false, session: null, hasError: false })).toEqual({ label: "Disconnected", tone: "idle" });
    expect(connectionStatus({ connected: true, session: session(), hasError: false })).toEqual({ label: "Connected", tone: "ok" });
    expect(connectionStatus({ connected: true, session: session(), hasError: true }).tone).toBe("error");
    expect(connectionStatus({ connected: true, session: session({ status: "ended" }), hasError: false }).label).toBe("Session ended");
  });

  it("explains why live video is off in a short label", () => {
    const caps = { media_streaming_enabled: true } as Capabilities;
    expect(liveOffReason(session(), caps)).toBeNull();
    expect(liveOffReason(session(), { ...caps, media_streaming_enabled: false })).toBe("Streaming off on backend");
    expect(liveOffReason(session(), null)).toBe("Streaming off on backend");
    expect(liveOffReason(session({ status: "expired" }), caps)).toBe("Session not active");
    expect(liveOffReason(session({ consent: { ...session().consent, live_stream: false } }), caps)).toBe("No live-stream consent");
  });
});

describe("metric lines", () => {
  it("flattens counts and skips nothing sensitive-looking by construction", () => {
    expect(metricLines({ frames_processed: 12, avg_ms: 40.5, by_status: { ok: 10, failed: 2 }, kinds: ["a"] })).toEqual([
      "frames processed: 12",
      "avg ms: 40.5",
      "by status › ok: 10",
      "by status › failed: 2",
      "kinds: a",
    ]);
    expect(metricLines(null)).toEqual([]);
  });
});

it("replaces duplicate refreshes before grouping, keeping exact capture and metadata", () => {
  const old = obs("same", "2026-11-28T12:00:00Z");
  const fresh = obs("same", "2026-11-28T12:00:01Z", {has_stored_image:true});
  const rows = groupTimelineRows([old, obs("other", old.captured_at), fresh, fresh]);
  expect(rows).toHaveLength(1);
  expect(rows[0].observations).toEqual([fresh, obs("other", old.captured_at)]);
});

it("keeps an overlapping observation group mounted when its anchor changes", () => {
  const a=obs("a","2026-11-28T12:00:00Z");
  const b=obs("b","2026-11-28T12:00:01Z");
  const c=obs("c","2026-11-28T12:00:02Z");
  const before=groupTimelineRows([b,a]);
  const after=retainTimelineRowKeys(before,groupTimelineRows([c,b]));
  expect(after[0].key).toBe(before[0].key);
  expect(after[0].observations).toEqual([c,b]);
});
it("removes unavailable, expired and unconsented rows from stored-only refreshes", () => {
  const now=Date.parse("2026-11-28T12:03:00Z");
  const expiry="2026-11-28T13:00:00Z";
  const valid=obs("valid","2026-11-28T12:00:01Z",{has_stored_image:true});
  const expired=obs("expired","2026-11-28T12:00:00Z",{has_stored_image:true});
  const absent=obs("absent",valid.captured_at,{has_stored_image:false});
  expect(storedTimelineItems([valid,expired,absent],true,expiry,now)).toEqual([valid]);
  expect(storedTimelineItems([valid],false,expiry,now)).toEqual([]);
  expect(storedTimelineItems([valid],true,new Date(now).toISOString(),now)).toEqual([]);
});

it("does not resurrect a rejected capture from an in-flight stored-only page", () => {
  const at="2026-11-28T12:00:00Z";
  const stale=obs("same",at,{has_stored_image:true});
  const fresh=obs("same","2026-11-28T12:00:01Z",{has_stored_image:true});
  const other=obs("other",at,{has_stored_image:true});
  const rejected=new Set(["same:"+at]);
  const items=storedTimelineItems([stale,fresh,other],true,"2026-11-28T13:00:00Z",Date.parse(at)+2000,rejected);
  expect(items).toEqual([fresh,other]);
});
