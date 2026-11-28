import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { StoredImageDisplay } from "./StoredObservationImage";
import type { StoredImageState } from "../panels/storedImage";

function render(state: StoredImageState) {
  return renderToStaticMarkup(createElement(StoredImageDisplay, {
    state, timestamp: "12:00:00", enlarge: vi.fn(), close: vi.fn(), reject: vi.fn(),
  }));
}

describe("stored-image UI", () => {
  it("shows a placeholder without image URLs or enlargement", () => {
    const html = render({ url: null, status: "unavailable", expanded: false });
    expect(html).toContain("Image unavailable");
    expect(html).not.toContain("<img");
    expect(html).not.toContain("<button");
  });

  it("renders a labeled thumbnail and enlargement control using only the temporary URL", () => {
    const html = render({ url: "blob:fixture", status: "available", expanded: false });
    expect(html).toContain('src="blob:fixture"');
    expect(html).toContain('aria-label="Enlarge stored face-blurred image at 12:00:00"');
    expect(html).toContain('width="112"');
    expect(html).not.toContain("/api/");
    expect(html).not.toContain("download=");
  });

  it("enlarges the same protected image in a named dialog with close and privacy explanation", () => {
    const html = render({ url: "blob:fixture", status: "available", expanded: true });
    expect(html).toContain('<dialog');
    expect(html).toContain('aria-label="Stored image at 12:00:00"');
    expect(html).toContain("Close image");
    expect(html).toContain("Automatic face blurring may miss faces");
    expect(html).toContain("No face recognition is performed");
  });

  it("removes enlarged pixels during revalidation and shows status", () => {
    const html = render({ url: null, status: "loading", expanded: true });
    expect(html).not.toContain("<img");
    expect(html).toContain("Rechecking image availability");
  });
});

it("suppresses per-member unavailable rectangles for a grouped timeline", () => {
  const html = renderToStaticMarkup(createElement(StoredImageDisplay, {
    state:{url:null,status:"unavailable",expanded:false}, timestamp:"exact capture",hideUnavailable:true,
    enlarge:vi.fn(),close:vi.fn(),reject:vi.fn(),
  }));
  expect(html).not.toContain("Image unavailable");
  expect(html).not.toContain("<img");
});

for (const [status, message] of [["loading","Checking image"],["expired","Image expired"],["unauthorized","Image access denied"],["unavailable","Image unavailable"]] as const) {
  it(`distinguishes ${status} without retained pixels`, () => {
    const html=render({url:null,status,expanded:false});
    expect(html).toContain(message);
    expect(html).not.toContain("<img");
  });
}
it("keeps the same thumbnail while announcing renewal", () => {
  const html=render({url:"blob:stable",status:"refreshing",expanded:true});
  expect(html.match(/src="blob:stable"/g)).toHaveLength(2);
  expect(html).toContain("Rechecking image");
  expect(html).not.toContain("Image unavailable");
});
