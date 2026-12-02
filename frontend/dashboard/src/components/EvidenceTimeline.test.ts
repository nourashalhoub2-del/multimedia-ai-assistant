import { describe, expect, it } from "vitest";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { Observation, ViewerClient } from "../api/client";
import { analysisStepText, enhancementTag, ObservationImages } from "./EvidenceTimeline";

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

it("renders one compact fallback for grouped missing JPEGs without requesting images", () => {
  const observations = Array.from({length:10}, (_,i) => ({observation_id:String(i),captured_at:"2026-11-28T12:00:00Z",has_stored_image:false} as Observation));
  const html = renderToStaticMarkup(createElement(ObservationImages, {
    observations, client:{} as ViewerClient, imagesEnabled:true, sessionExpiresAt:"", onAuthError:()=>{},
  }));
  expect(html.match(/Image unavailable/g)).toHaveLength(1);
  expect(html).not.toContain("stored-observation-image");
  expect(html).not.toContain("<img");
});
