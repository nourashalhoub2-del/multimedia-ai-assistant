import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { HistoryItem } from "../api/client";
import { QaHistoryPanel } from "./QaHistoryPanel";

const base: HistoryItem = {
  answer_id: "answer", session_id: "session", question_text: "Describe this image.",
  answer_text: "A chair.", language: "en", created_at: "2026-11-29T12:00:00Z",
  uncertainty: { level: "medium", reason_code: null, message: "Grounded" }, evidence_refs: [],
};

describe("answer provenance", () => {
  it("shows exact deterministic eligibility reasons", () => {
    const item: HistoryItem = { ...base, generation_eligibility_reason: "unsupported_scene_phrase" };
    const html = renderToStaticMarkup(createElement(QaHistoryPanel, { items: [item], filtered: [item],
      hasMore: false, loadingMore: false, onLoadMore: () => {} }));
    expect(html).toContain("Generation route: unsupported scene phrase");
  });
  it.each([
    ["generation", "accepted", null, "Source: generation"],
    ["formatted_generation", "accepted", null, "Source: formatted generation"],
    ["template", "rejected", "model_rejected:ungrounded_object", "Fallback: model_rejected:ungrounded_object"],
    ["template", "fallback", "inference_timeout", "Generation: fallback"],
    [undefined, undefined, undefined, "Source: unrecorded"],
  ] as const)("renders %s / %s", (source, status, reason, expected) => {
    const item: HistoryItem = { ...base, answer_source: source, generation_status: status, fallback_reason: reason };
    const html = renderToStaticMarkup(createElement(QaHistoryPanel, { items: [item], filtered: [item], hasMore: false, loadingMore: false, onLoadMore: () => {} }));
    expect(html).toContain(expected);
  });
});
