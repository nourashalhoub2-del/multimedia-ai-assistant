import { describe, expect, it } from "vitest";
import { analysisStepText, enhancementTag } from "./EvidenceTimeline";

describe("analysis status wording", () => {
  it("distinguishes an OCR cadence skip from an unavailable provider", () => {
    expect(analysisStepText(
      { provider: "paddleocr", model_version: null, status: "skipped", issue: "cadence_5s" },
      "Text",
    )).toBe("Text: skipped (read every 5 s)");
    expect(analysisStepText(
      { provider: "paddleocr", model_version: null, status: "unavailable" },
      "Text",
    )).toBe("Text: not analysed (paddleocr unavailable)");
  });
});

describe("enhancement tag", () => {
  it("shows a small tag only for enhanced frames", () => {
    expect(enhancementTag({ enhancement: "clahe+gamma" })).toBe("enhanced: clahe+gamma");
    expect(enhancementTag({ enhancement: "clahe+gamma+unsharp" })).toBe("enhanced: clahe+gamma+unsharp");
    expect(enhancementTag({ enhancement: null })).toBeNull();
    expect(enhancementTag({})).toBeNull();
    expect(enhancementTag({ enhancement: "  " })).toBeNull();
  });
});
