import { describe, expect, it } from "vitest";
import { analysisStepText } from "./EvidenceTimeline";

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
