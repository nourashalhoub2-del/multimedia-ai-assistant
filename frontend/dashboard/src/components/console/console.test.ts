import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { Capabilities, HistoryItem, Observation, ProactiveAlert, Session, ViewerClient } from "../../api/client";
import { AlertsPanel } from "../AlertsPanel";
import { ObservationImages } from "../EvidenceTimeline";
import { LiveStreamPanel } from "../LiveStreamPanel";
import { OperatorMessagingPanel } from "../OperatorMessagingPanel";
import { QaHistoryPanel } from "../QaHistoryPanel";
import SessionViewer from "../SessionViewer";
import { Brand } from "./Brand";
import { SessionCard } from "./SessionCard";
import { StatusPanel } from "./StatusPanel";
import { SystemTab } from "./SystemTab";
import { nextTabIndex, Tabs } from "./Tabs";

const html = (el: Parameters<typeof renderToStaticMarkup>[0]) => renderToStaticMarkup(el);
const visible = (markup: string) => markup.replace(/<span class="visually-hidden">[^<]*<\/span>/g, "");

const box = { x_min: 0.1, y_min: 0.1, x_max: 0.5, y_max: 0.5 };
const observation = (over: Partial<Observation> = {}): Observation => ({
  observation_id: "o1",
  captured_at: "2026-12-01T12:00:00Z",
  detections: [{ label: "chair", confidence: 0.9, bbox: box }, { label: "laptop", confidence: 0.8, bbox: box }],
  ocr_lines: [
    { text: "EXIT", confidence: 0.95, language: "en", bbox: box },
    { text: "gma", confidence: 0.4, language: "en", bbox: box },
    { text: "cORe", confidence: 0.9, language: "en", bbox: box },
  ],
  quality_score: 0.4,
  quality_issues: ["image_too_dark", "image_blurry"],
  detection: { provider: "yolo", model_version: "1", status: "ok" },
  ocr: { provider: "paddle", model_version: "1", status: "ok" },
  ...over,
});
const alert = (over: Partial<ProactiveAlert>): ProactiveAlert => ({
  event_id: String(over.seq ?? 1), seq: 1, session_id: "s", timestamp: "2026-12-01T12:00:00Z",
  alert_type: "wall", severity: "warning", message: "Wall close ahead.", frame_id: "f",
  confidence: 0.9, announce: true, ...over,
});

describe("connect screen", () => {
  it("is branded and explains how to connect", () => {
    const markup = html(createElement(SessionViewer));
    expect(markup).toContain("ViewSense");
    expect(markup).toContain("Helper console");
    expect(markup).toContain("Not connected");
    expect(markup).toContain("Scan QR code from the phone");
    expect(markup).toContain("Large text");
    expect(markup).toMatch(/<img[^>]+src="[^"]*logo_light[^"]*"/);
  });

  it("uses the white logo in dark mode", () => {
    expect(html(createElement(Brand, { theme: "dark" }))).toMatch(/logo_dark/);
    expect(html(createElement(Brand, { theme: "light" }))).toMatch(/logo_light/);
  });
});

describe("status panel", () => {
  it("shows objects as chips, real text only, quality chips and a red wall warning", () => {
    const markup = html(createElement(StatusPanel, {
      observation: observation(), alerts: [alert({})], alertsEnabled: true,
    }));
    expect(markup).toContain('class="chip chip-object">chair</li>');
    expect(markup).toContain("EXIT");
    expect(markup).not.toContain("gma");
    expect(markup).not.toContain("cORe");
    expect(markup).toContain("Too dark");
    expect(markup).toContain("Blurry");
    expect(markup).toContain("alert-card alert-warning");
    expect(markup).toContain("Warning: Wall close ahead.");
  });

  it("keeps information neutral and has calm empty states", () => {
    const info = html(createElement(StatusPanel, {
      observation: observation({ ocr_lines: [], quality_issues: [] }),
      alerts: [alert({ alert_type: "proximity", message: "Large chair in view." })], alertsEnabled: true,
    }));
    expect(info).toContain("alert-card alert-info");
    expect(info).toContain("No readable text");
    expect(info).not.toContain("Image quality");
    const empty = html(createElement(StatusPanel, { observation: null, alerts: [], alertsEnabled: true }));
    expect(empty).toContain("Waiting for the first analysed frame");
    expect(empty).toContain("No warnings received");
  });
});

describe("warnings tab", () => {
  it("uses cards: red for real warnings, muted information", () => {
    const markup = html(createElement(AlertsPanel, { alerts: [
      alert({ seq: 2, event_id: "b", alert_type: "sign", severity: "information", message: "Sign: EXIT" }),
      alert({ seq: 1, event_id: "a" }),
    ] }));
    expect(markup.indexOf("Sign: EXIT")).toBeLessThan(markup.indexOf("Wall close ahead."));
    expect(markup).toContain("alert-card alert-warning");
    expect(markup).toContain("alert-card alert-info");
    expect(markup).toContain("Spoken information");
    expect(html(createElement(AlertsPanel, { alerts: [] }))).toContain("No warnings received");
  });
});

describe("questions and answers", () => {
  const item = (level: HistoryItem["uncertainty"]["level"]): HistoryItem => ({
    answer_id: level, session_id: "s", question_text: "What is in front of me?", answer_text: "A chair.",
    language: "en", uncertainty: { level, reason_code: null, message: "" }, evidence_refs: [],
    created_at: "2026-12-01T12:00:00Z",
  });

  it("is a chat list with certainty badges", () => {
    const items = [item("low"), item("medium"), item("high")];
    const markup = html(createElement(QaHistoryPanel, {
      items, filtered: items, hasMore: false, loadingMore: false, onLoadMore: () => {},
    }));
    expect(markup).toContain('class="qa-q"');
    expect(markup).toContain('class="qa-a"');
    expect(markup).toContain("Clear");
    expect(markup).toContain("Partly sure");
    expect(markup).toContain("Not sure");
  });

  it("has friendly empty states", () => {
    const none = html(createElement(QaHistoryPanel, { items: [], filtered: [], hasMore: false, loadingMore: false, onLoadMore: () => {} }));
    expect(none).toContain("No questions yet");
    const noMatch = html(createElement(QaHistoryPanel, { items: [item("low")], filtered: [], hasMore: false, loadingMore: false, onLoadMore: () => {} }));
    expect(noMatch).toContain("No questions match");
  });
});

describe("timeline images", () => {
  it("shows a small icon, not repeated text, when photos are not kept", () => {
    const observations = Array.from({ length: 5 }, (_, i) => ({ observation_id: String(i), captured_at: "2026-12-01T12:00:00Z" } as Observation));
    const markup = html(createElement(ObservationImages, {
      observations, client: {} as ViewerClient, imagesEnabled: false, sessionExpiresAt: "", onAuthError: () => {},
    }));
    expect(markup).toContain("thumb-placeholder");
    expect(visible(markup)).not.toContain("Image unavailable");
    expect(markup).not.toContain("<img");
  });
});

describe("system tab", () => {
  const caps = {
    frame_ingestion_enabled: true, media_streaming_enabled: true, proactive_alerts_enabled: true,
    answer_provider: "grounded", answer_languages: ["en", "ar"],
    answer_language_certification: { en: "certified", ar: "draft_provider_only_not_benchmarked" },
    decoder: { provider: "pillow", state: "ready", reason: null },
    object_detection: { provider: "yolo", state: "ready", reason: null },
    ocr: { provider: "paddle", state: "ready", reason: null },
    speech_to_text: { provider: "whisper", state: "not_loaded", reason: null },
    text_to_speech: { provider: "none", state: "not_configured", reason: null },
    vision_metrics: { counters: { completed_detection: 42 }, latency: { detection: { mean_ms: 120 } } },
    note: "",
  } as unknown as Capabilities;

  it("shows KPI tiles, plain wording and collapsed raw metrics", () => {
    const markup = html(createElement(SystemTab, { caps, health: null, streamPhase: "connected" }));
    expect(markup).toContain("Frames analysed");
    expect(markup).toContain(">42<");
    expect(markup).toContain("120 ms");
    expect(markup).toContain("English: certified · Arabic: draft");
    expect(markup).not.toContain("draft_provider_only_not_benchmarked");
    expect(markup).toMatch(/<details class="raw-metrics"><summary>Raw metrics/);
    expect(markup).not.toMatch(/<details[^>]* open/);
    expect(markup).toContain("Health check failed");
  });
});

describe("session card", () => {
  it("shows a short id with a copy button and clear consent labels", () => {
    const session = {
      session_id: "7c9e6679-7425-40de-944b-e07fc1f90ae7", status: "active", room_name: "r",
      created_at: "2026-12-01T12:00:00Z", expires_at: "2026-12-01T13:00:00Z", ended_at: null,
      consent: { policy_version: "1", camera: true, microphone: false, live_stream: true, image_storage: false,
        media_persistence: false, recorded_at: "2026-12-01T12:00:00Z" },
    } as Session;
    const markup = html(createElement(SessionCard, { session }));
    expect(markup).toContain(">7c9e6679<");
    expect(markup).toContain("Copy full session ID");
    expect(markup).toContain("Allowed");
    expect(markup).toContain("Not allowed");
    expect(markup).not.toContain("not supported");
  });
});

describe("tabs", () => {
  it("are an accessible tablist", () => {
    const markup = html(createElement(Tabs, { label: "Session details", active: "b", onChange: () => {}, tabs: [
      { id: "a", label: "Timeline", content: "A" },
      { id: "b", label: "Warnings", badge: 3, content: "B" },
    ] }));
    expect(markup).toContain('role="tablist"');
    expect(markup).toMatch(/aria-selected="true"[^>]*>Warnings/);
    expect(markup).toContain('role="tabpanel"');
    expect(markup).toContain(">B<");
    expect(markup).not.toContain(">A<");
  });

  it("arrow keys wrap around", () => {
    expect(nextTabIndex(0, "ArrowLeft", 5)).toBe(4);
    expect(nextTabIndex(4, "ArrowRight", 5)).toBe(0);
    expect(nextTabIndex(2, "End", 5)).toBe(4);
    expect(nextTabIndex(2, "Enter", 5)).toBeNull();
  });
});

describe("message the user", () => {
  it("is visible and states the dashboard never publishes media", () => {
    const markup = html(createElement(OperatorMessagingPanel, {
      sessionId: "s", streamPhase: "connecting", operatorGrantsAvailable: true,
    }));
    expect(markup).toContain("Message the user");
    expect(markup).toContain("never publishes camera or microphone");
    expect(markup).toContain("Waiting for the live video to connect");
  });
});

describe("live video", () => {
  it("starts tall (portrait) with a boxes toggle and no LIVE badge until connected", () => {
    const markup = html(createElement(LiveStreamPanel, {
      apiBase: "http://192.168.1.2:8000", sessionId: "s", viewerBearer: "vs_x", enabled: true,
    }));
    expect(markup).toContain("live-video-shell portrait");
    expect(markup).toContain("aspect-ratio:3 / 4");
    expect(markup).toContain("Show boxes");
    expect(markup).not.toContain("live-badge");
    expect(markup).toContain("Live video is starting");
    expect(markup).not.toContain("vs_x");
  });
});
