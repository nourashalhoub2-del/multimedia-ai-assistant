import { describe, expect, it, vi } from "vitest";
import { createViewerClient } from "./client";

const sessionId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const observationId = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const credential = "vs_viewer_credential_abcdefghijklmnopqrst";
const jpeg = new Uint8Array([255, 216, 255, 224, 0, 255, 217]);

function setup(response: Response) {
  const fetchImpl = vi.fn(async () => response);
  return { fetchImpl, client: createViewerClient({ baseUrl: "http://localhost:8000/api/v1/",
    sessionId, credential, fetchImpl }) };
}

describe("authenticated stored JPEG reads", () => {
  it("uses only the anonymized endpoint, bearer header, no caching/cookies/referrer/redirects", async () => {
    const { client, fetchImpl } = setup(new Response(jpeg, { headers: { "Content-Type": "image/jpeg" } }));
    expect((await client.getStoredImage(observationId))?.type).toBe("image/jpeg");
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [URL, RequestInit];
    expect(url.href).toBe(`http://localhost:8000/api/v1/sessions/${sessionId}/observations/${observationId}/image`);
    expect(url.href).not.toContain(credential);
    expect(init).toMatchObject({ method: "GET", cache: "no-store", credentials: "omit",
      redirect: "error", referrerPolicy: "no-referrer",
      headers: { Authorization: `Bearer ${credential}`, Accept: "image/jpeg" } });
  });

  it("treats deleted, expired, disabled or unconsented 404 images as unavailable", async () => {
    expect(await setup(new Response(null, { status: 404 })).client.getStoredImage(observationId)).toBeNull();
  });

  for (const [status, kind] of [[401, "unauthorized"], [403, "forbidden"], [503, "unavailable"]] as const) {
    it(`preserves ${status} authorization/service failures`, async () => {
      await expect(setup(new Response(null, { status })).client.getStoredImage(observationId))
        .rejects.toMatchObject({ kind, status });
    });
  }

  for (const [body, mime] of [[jpeg, "text/html"], [new Uint8Array([1, 2, 3]), "image/jpeg"],
    [new Uint8Array(200_001), "image/jpeg"]] as const) {
    it(`rejects invalid binary content (${mime}, ${body.length} bytes)`, async () => {
      await expect(setup(new Response(body, { headers: { "Content-Type": mime } })).client.getStoredImage(observationId))
        .rejects.toMatchObject({ kind: "invalid_response" });
    });
  }

  it("rejects path injection and pre-cancelled reads without sending credentials", async () => {
    const { client, fetchImpl } = setup(new Response(jpeg));
    await expect(client.getStoredImage("../original" )).rejects.toMatchObject({ kind: "bad_request" });
    const controller = new AbortController();
    controller.abort();
    await expect(client.getStoredImage(observationId, controller.signal)).rejects.toMatchObject({ kind: "aborted" });
    expect(fetchImpl).not.toHaveBeenCalled();
  });
});

it("binds JPEG requests to the exact displayed capture", async () => {
  const {client, fetchImpl} = setup(new Response(jpeg, {headers: {"Content-Type":"image/jpeg"}}));
  const captured = "2026-11-28T12:00:00.123+00:00";
  await client.getStoredImage(observationId, undefined, captured);
  const url = fetchImpl.mock.calls[0][0] as unknown as URL;
  expect(url.searchParams.get("captured_at")).toBe(captured);
  expect(url.pathname).toContain(observationId);
});
it("combines stored-image filtering with labels, text, order and cursor", async () => {
  const {client, fetchImpl} = setup(Response.json({session_id:sessionId, observations:[], next_cursor:null}));
  await client.listObservations({stored_images_only:true,labels:["chair"],text:"EXIT",order:"asc",cursor:"opaque",limit:2});
  const url = fetchImpl.mock.calls[0][0] as unknown as URL;
  expect(Object.fromEntries(url.searchParams)).toMatchObject({stored_images_only:"true",label:"chair",text:"EXIT",order:"asc",cursor:"opaque",limit:"2"});
});
