import { describe, expect, it } from "vitest";
import { normalizeBaseUrl } from "./client";

describe("normalizeBaseUrl (B3 LAN manual test prep)", () => {
  it("appends /api/v1/ when only host:port is given", () => {
    expect(normalizeBaseUrl("http://192.168.1.119:8000")).toBe(
      "http://192.168.1.119:8000/api/v1/",
    );
  });

  it("preserves an explicit /api/v1 path", () => {
    expect(normalizeBaseUrl("http://127.0.0.1:8000/api/v1")).toBe(
      "http://127.0.0.1:8000/api/v1/",
    );
  });
});