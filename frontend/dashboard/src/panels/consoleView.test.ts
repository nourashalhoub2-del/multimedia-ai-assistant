import { describe, expect, it } from "vitest";
import type { Capabilities, Session } from "../api/client";
import {
  alertTone,
  certaintyBadge,
  certificationWord,
  connectionChip,
  ERROR_TEXT,
  isReadableText,
  languageCertification,
  qualityChips,
  readableLines,
  shortSessionId,
  similarityValue,
  systemKpis,
  updatedAgo,
  videoAspect,
} from "./consoleView";

const session = (status: Session["status"] = "active") => ({ status } as Session);

describe("connection chip", () => {
  it("covers the demo states", () => {
    const base = { loading: false, hasError: false, streamPhase: "disabled" as const };
    expect(connectionChip({ ...base, connected: false, session: null }).label).toBe("Not connected");
    expect(connectionChip({ ...base, connected: true, loading: true, session: null }).label).toBe("Connecting");
    expect(connectionChip({ ...base, connected: true, session: session(), streamPhase: "connected" }))
      .toEqual({ label: "Live", tone: "live" });
    expect(connectionChip({ ...base, connected: true, session: session() }).label).toBe("Connected");
    expect(connectionChip({ ...base, connected: true, session: session("ended") }).label).toBe("Session ended");
    expect(connectionChip({ ...base, connected: true, hasError: true, session: session() }).tone).toBe("error");
  });

  it("says how fresh the data is", () => {
    const now = new Date("2026-12-01T12:00:10Z");
    expect(updatedAgo(new Date("2026-12-01T12:00:10Z"), now)).toBe("Updated just now");
    expect(updatedAgo(new Date("2026-12-01T12:00:00Z"), now)).toBe("Updated 10 s ago");
    expect(updatedAgo(new Date("2026-12-01T11:57:00Z"), now)).toBe("Updated 3 min ago");
  });

  it("shows a short session id and a helpful network error", () => {
    expect(shortSessionId("7c9e6679-7425-40de-944b-e07fc1f90ae7")).toBe("7c9e6679");
    expect(ERROR_TEXT.network).toContain("check the laptop IP");
  });
});

describe("readable OCR text", () => {
  it.each([
    ["EXIT", 0.95, true],
    ["Emergency exit", 0.7, true],
    ["خروج", 0.9, true],
    ["Room 204", 0.9, true],
    ["gma", 0.5, false],
    ["isxn", 0.55, false],
    ["cORe", 0.9, false],
    ["xq", 0.99, false],
    ["bcdfg", 0.9, false],
    ["Welcome", 0.4, false],
  ])("%s (%s) -> %s", (text, confidence, expected) => {
    expect(isReadableText({ text, confidence })).toBe(expected);
  });

  it("keeps real lines once, in order", () => {
    expect(readableLines([
      { text: "EXIT", confidence: 0.95 }, { text: "gma", confidence: 0.4 },
      { text: "exit", confidence: 0.9 }, { text: "Push", confidence: 0.9 },
    ])).toEqual(["EXIT", "Push"]);
  });
});

describe("plain wording", () => {
  it("quality chips", () => {
    expect(qualityChips(["image_too_dark", "image_blurry"])).toEqual(["Too dark", "Blurry"]);
    expect(qualityChips(["image_blurry", "image_mild_blur"])).toEqual(["Slightly blurry"]);
  });

  it("answer certainty badges", () => {
    expect(certaintyBadge("low").label).toBe("Clear");
    expect(certaintyBadge("medium").label).toBe("Partly sure");
    expect(certaintyBadge("high").label).toBe("Not sure");
  });

  it("language certification without raw codes", () => {
    expect(certificationWord("draft_provider_only_not_benchmarked")).toBe("draft");
    expect(languageCertification({ en: "certified", ar: "draft_provider_only_not_benchmarked" }))
      .toBe("English: certified · Arabic: draft");
  });

  it("only the three hazards are red warnings", () => {
    expect(alertTone({ alert_type: "wall", severity: "warning" })).toBe("warning");
    expect(alertTone({ alert_type: "closed_door", severity: "warning", value: "door" })).toBe("warning");
    expect(alertTone({ alert_type: "camera_blocked" })).toBe("warning");
    expect(alertTone({ alert_type: "closed_door", severity: "warning", value: "open door" })).toBe("info");
    expect(alertTone({ alert_type: "proximity", severity: "warning" })).toBe("info");
    expect(alertTone({ alert_type: "sign", severity: "information" })).toBe("info");
    expect(alertTone({ alert_type: "wall", severity: "information" })).toBe("info");
  });
});

describe("system KPIs", () => {
  it("reads counters and latency means", () => {
    const caps = {
      vision_metrics: {
        counters: { completed_detection: 1234, near_duplicate: 56, quality_flagged: 7 },
        latency: { detection: { mean_ms: 181.4 }, ocr: { mean_ms: 902.6 }, embedding: { mean_ms: 64 } },
      },
    } as unknown as Capabilities;
    const kpis = Object.fromEntries(systemKpis(caps, "connected").map((k) => [k.label, k.value]));
    expect(kpis).toMatchObject({
      "Frames analysed": (1234).toLocaleString(),
      "Avg detection": "181 ms",
      "Avg text reading": "903 ms",
      "Avg embedding": "64 ms",
      "Live stream": "Live",
      "Near-duplicates skipped": "56",
      "Quality-flagged frames": "7",
    });
  });

  it("shows dashes when metrics are missing", () => {
    expect(systemKpis(null, "disabled").every((k) => k.value === "—" || k.value === "Off")).toBe(true);
  });
});

describe("video and similarity", () => {
  it("keeps a portrait stream tall", () => {
    expect(videoAspect(720, 960)).toBe("720 / 960");
    expect(videoAspect(0, 0)).toBe("3 / 4");
  });

  it("clamps similarity for a meter", () => {
    expect(similarityValue(0.24)).toBe(0.24);
    expect(similarityValue(1.2)).toBe(1);
    expect(similarityValue(-0.1)).toBe(0);
  });
});
