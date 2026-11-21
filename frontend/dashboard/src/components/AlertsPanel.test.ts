import { describe, expect, it } from "vitest";
import { alertDisplayGroups } from "./AlertsPanel";

describe("automatic warning panels", () => {
  it("puts the newest warning in Latest and keeps a newest-first timeline", () => {
    const base = {
      session_id: "s",
      frame_id: "f",
      confidence: 0.9,
      alert_type: "sign" as const,
      announce: true,
    };
    const alerts = [
      { ...base, event_id: "one", seq: 1, timestamp: "2026-11-21T00:00:00Z", message: "Sign: EXIT" },
      { ...base, event_id: "two", seq: 2, timestamp: "2026-11-21T00:00:01Z", message: "Sign: STOP" },
    ];
    const groups = alertDisplayGroups(alerts);
    expect(groups.latest?.message).toBe("Sign: STOP");
    expect(groups.timeline.map((alert) => alert.seq)).toEqual([2, 1]);
  });

  it("keeps information-only events in the timeline but not Latest", () => {
    const base = {
      session_id: "s",
      frame_id: "f",
      confidence: 0.9,
    };
    const alerts = [
      { ...base, event_id: "warning", seq: 1, timestamp: "2026-11-21T00:00:00Z", message: "Sign: EXIT", alert_type: "sign" as const, announce: true },
      { ...base, event_id: "info", seq: 2, timestamp: "2026-11-21T00:00:01Z", message: "The camera view changed.", alert_type: "scene_change" as const, announce: false },
    ];
    const groups = alertDisplayGroups(alerts);
    expect(groups.latest?.event_id).toBe("warning");
    expect(groups.timeline.map((alert) => alert.event_id)).toEqual(["info", "warning"]);
  });
});
