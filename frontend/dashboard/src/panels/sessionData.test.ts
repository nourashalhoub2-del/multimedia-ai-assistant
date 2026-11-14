import { describe, expect, it } from "vitest";
import type { EvidenceRef, FramePreview, HistoryItem } from "../api/client";
import {
  assertMatchingSessionId,
  assertPollIntervalMs,
  DEFAULT_SESSION_POLL_MS,
  filterFrames,
  filterHistory,
  formatDetectionPreview,
  formatEvidenceRefSummary,
  formatOcrPreview,
  formatQualityPercent,
  MIN_SESSION_POLL_MS,
} from "./sessionData";

const frame: FramePreview = {
  frame_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  captured_at: "2026-11-01T12:00:00Z",
  quality_score: 0.82,
  ocr_preview: ["EXIT"],
  detection_preview: ["door", "sign"],
};

const historyItem: HistoryItem = {
  answer_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
  session_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
  question_text: "What does the sign say?",
  answer_text: "EXIT",
  language: "en",
  uncertainty: { level: "low", reason_code: null, message: "Grounded" },
  evidence_refs: [
    {
      frame_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      captured_at: "2026-11-01T12:00:00Z",
      relevance_score: 0.9,
      ocr_snippets: ["EXIT"],
      detection_labels: ["sign"],
    },
  ],
  created_at: "2026-11-01T12:01:00Z",
};

describe("polling interval", () => {
  it("enforces minimum 5 second polling", () => {
    expect(assertPollIntervalMs(1000)).toBe(MIN_SESSION_POLL_MS);
    expect(assertPollIntervalMs(4999)).toBe(MIN_SESSION_POLL_MS);
    expect(assertPollIntervalMs(5000)).toBe(5000);
    expect(assertPollIntervalMs(DEFAULT_SESSION_POLL_MS)).toBe(15_000);
  });
});

describe("session isolation", () => {
  it("rejects mismatched session_id pages", () => {
    expect(() =>
      assertMatchingSessionId("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
    ).toThrow("session_id mismatch");
    expect(() =>
      assertMatchingSessionId("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"),
    ).not.toThrow();
  });
});

describe("frame rendering helpers", () => {
  it("formats OCR and detection previews", () => {
    expect(formatDetectionPreview(frame.detection_preview)).toBe("door, sign");
    expect(formatOcrPreview(frame.ocr_preview)).toBe('"EXIT"');
    expect(formatQualityPercent(frame.quality_score)).toBe("82%");
  });

  it("filters frames by OCR or detection text", () => {
    expect(filterFrames([frame], "exit")).toHaveLength(1);
    expect(filterFrames([frame], "window")).toHaveLength(0);
  });

  it("handles empty frames list", () => {
    expect(formatDetectionPreview([])).toBe("none detected");
    expect(formatOcrPreview([])).toBe("none read");
  });
});

describe("history rendering helpers", () => {
  it("filters Q&A by question or answer", () => {
    expect(filterHistory([historyItem], "sign")).toHaveLength(1);
    expect(filterHistory([historyItem], "unknown")).toHaveLength(0);
  });

  it("summarizes evidence refs without inventing imagery", () => {
    const summary = formatEvidenceRefSummary(historyItem.evidence_refs);
    expect(summary).toContain("objects: sign");
    expect(summary).toContain("text: EXIT");
    expect(summary).toContain("relevance 90%");
  });

  it("empty evidence refs", () => {
    expect(formatEvidenceRefSummary([])).toBe("No linked evidence frames.");
  });
});

describe("evidence ref edge cases", () => {
  it("omits missing optional fields", () => {
    const ref: EvidenceRef = {
      frame_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      captured_at: "2026-11-01T00:00:00Z",
      relevance_score: null,
      ocr_snippets: null,
      detection_labels: null,
    };
    expect(formatEvidenceRefSummary([ref])).toContain("frame aaaaaaaa");
  });
});
