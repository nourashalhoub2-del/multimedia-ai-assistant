import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { SemanticFrameResult } from "./SemanticFrameSearch";
import type { ViewerClient } from "../api/client";

const match = { observation_id: "capture-1", captured_at: "2026-11-29T12:00:00Z",
  objects: ["laptop", "cup"], text: ["TEA"], similarity: .24 };
function render(imagesEnabled: boolean) {
  return renderToStaticMarkup(createElement(SemanticFrameResult, { match, imagesEnabled,
    client: {} as ViewerClient, sessionExpiresAt: "2026-11-29T13:00:00Z", onAuthError: () => {} }));
}
it("labels cosine explicitly and keeps matching capture evidence together", () => {
  const html = render(false);
  expect(html).toContain("Cosine 0.240");
  expect(html).not.toContain("%");
  expect(html).toContain("laptop, cup");
  expect(html).toContain("TEA");
  expect(html).toContain(match.captured_at);
});
it("mounts the existing capture-bound private-image lease only with image consent", () => {
  expect(render(false)).not.toContain("stored-observation-image");
  const html = render(true);
  expect(html).toContain("stored-observation-image");
  expect(html).toContain("capture-1");
  expect(html).not.toContain("Image unavailable");
  expect(html).not.toContain("/api/");
  expect(html).not.toContain("<img"); // pixels arrive exclusively via authenticated lease
});
