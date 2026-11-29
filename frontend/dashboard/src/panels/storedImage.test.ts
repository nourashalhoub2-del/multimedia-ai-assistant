import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import { StoredImageLease } from "./storedImage";

const now = Date.parse("2026-11-28T12:00:00Z");
const jpeg = new Blob([new Uint8Array([255, 216, 255])], { type: "image/jpeg" });
let nextUrl = 0;

function setup(age = 0, enabled = true) {
  const getStoredImage = vi.fn().mockResolvedValue(jpeg);
  const auth = vi.fn();
  const lease = new StoredImageLease({ getStoredImage }, "observation", new Date(now - age).toISOString(),
    new Date(now + 3600_000).toISOString(), enabled, auth);
  return { getStoredImage, auth, lease };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(now);
  vi.spyOn(URL, "createObjectURL").mockImplementation(() => `blob:fixture-${++nextUrl}`);
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
});
afterEach(() => { vi.clearAllTimers(); vi.useRealTimers(); vi.restoreAllMocks(); });

describe("memory-only image leases", () => {
  it("revokes undecodable pixels and replaces an enlargement with the placeholder", async () => {
    const { lease } = setup();
    lease.start();
    await vi.advanceTimersByTimeAsync(0);
    lease.expand();
    lease.discard();
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1);
    expect(lease.snapshot()).toEqual({ url: null, status: "unavailable", expanded: false });
    lease.stop();
  });
  it("loads, enlarges, closes and revokes every object URL on disconnect", async () => {
    const { lease } = setup();
    lease.start();
    await vi.advanceTimersByTimeAsync(0);
    expect(lease.snapshot().status).toBe("available");
    lease.expand();
    expect(lease.snapshot().expanded).toBe(true);
    lease.collapse();
    expect(lease.snapshot().expanded).toBe(false);
    const url = lease.snapshot().url;
    lease.stop();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith(url);
    expect(lease.snapshot()).toEqual({ url: null, status: "unavailable", expanded: false });
  });

  it("expires at capture age 180 seconds and closes enlargement without network activity", async () => {
    const { lease, getStoredImage } = setup(179_000);
    lease.start();
    await vi.advanceTimersByTimeAsync(0);
    lease.expand();
    await vi.advanceTimersByTimeAsync(1000);
    expect(lease.snapshot().url).toBeNull();
    expect(lease.snapshot().expanded).toBe(false);
    expect(getStoredImage).toHaveBeenCalledTimes(1);
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1);
  });

  it("enforces earlier session expiry", async () => {
    const getStoredImage = vi.fn().mockResolvedValue(jpeg);
    const lease = new StoredImageLease({ getStoredImage }, "id", new Date(now).toISOString(),
      new Date(now + 100).toISOString(), true, vi.fn());
    lease.start();
    await vi.advanceTimersByTimeAsync(100);
    expect(lease.snapshot().url).toBeNull();
  });

  for (const [age, enabled] of [[180_000, true], [0, false]] as const) {
    it(`does not fetch expired or unconsented images (${age}, ${enabled})`, async () => {
      const { lease, getStoredImage } = setup(age, enabled);
      lease.start();
      await vi.advanceTimersByTimeAsync(10_000);
      expect(getStoredImage).not.toHaveBeenCalled();
      expect(lease.snapshot().url).toBeNull();
    });
  }

  it("removes deleted/revoked images at revalidation and frees the old URL", async () => {
    const { lease, getStoredImage } = setup();
    getStoredImage.mockResolvedValueOnce(jpeg).mockResolvedValue(null);
    lease.start();
    await vi.advanceTimersByTimeAsync(0);
    lease.expand();
    const url = lease.snapshot().url;
    await vi.advanceTimersByTimeAsync(5000);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith(url);
    expect(lease.snapshot()).toEqual({ url: null, status: "unavailable", expanded: false });
    lease.stop();
  });

  for (const kind of ["unauthorized", "forbidden"] as const) {
    it(`clears pixels and reports ${kind} without retrying`, async () => {
      const { lease, getStoredImage, auth } = setup();
      getStoredImage.mockRejectedValue(new ApiError(kind, kind === "unauthorized" ? 401 : 403));
      lease.start();
      await vi.advanceTimersByTimeAsync(15_000);
      expect(getStoredImage).toHaveBeenCalledTimes(1);
      expect(auth).toHaveBeenCalledWith(kind);
      expect(lease.snapshot().url).toBeNull();
    });
  }

  it("discards in-flight responses after disconnection, even if fetch ignores abort", async () => {
    const { lease, getStoredImage } = setup();
    let resolve!: (value: Blob) => void;
    getStoredImage.mockReturnValue(new Promise((done) => { resolve = done; }));
    lease.start();
    lease.stop();
    resolve(jpeg);
    await vi.advanceTimersByTimeAsync(0);
    expect(URL.createObjectURL).not.toHaveBeenCalled();
    expect(lease.snapshot().url).toBeNull();
  });

  it("clears old pixels while a slow revalidation is pending", async () => {
    const { lease, getStoredImage } = setup();
    getStoredImage.mockResolvedValueOnce(jpeg).mockReturnValue(new Promise(() => {}));
    lease.start();
    await vi.advanceTimersByTimeAsync(0);
    await vi.advanceTimersByTimeAsync(5000);
    expect(lease.snapshot().url).toBeNull();
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1);
    lease.stop();
  });

  it("supports StrictMode restart and ignores previous-generation responses", async () => {
    const { lease, getStoredImage } = setup();
    let resolve!: (value: Blob) => void;
    getStoredImage.mockReturnValueOnce(new Promise((done) => { resolve = done; })).mockResolvedValue(jpeg);
    lease.start(); lease.stop(); lease.start();
    resolve(jpeg);
    await vi.advanceTimersByTimeAsync(0);
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
    lease.stop();
  });
});

it("revalidates the same observation ID and exact capture on every lease refresh", async () => {
  const {lease,getStoredImage} = setup();
  lease.start();
  await vi.advanceTimersByTimeAsync(5000);
  expect(getStoredImage).toHaveBeenCalledTimes(2);
  for (const args of getStoredImage.mock.calls) {
    expect(args[0]).toBe("observation");
    expect(args[2]).toBe(new Date(now).toISOString());
  }
  lease.stop();
});

it("retains identical authorized pixels and the object URL across early renewal", async () => {
  const {lease,getStoredImage} = setup();
  lease.start();
  await vi.advanceTimersByTimeAsync(0);
  const url = lease.snapshot().url;
  lease.expand();
  await vi.advanceTimersByTimeAsync(8000);
  expect(getStoredImage).toHaveBeenCalledTimes(3);
  expect(lease.snapshot()).toEqual({url,status:"available",expanded:true});
  expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
  expect(URL.revokeObjectURL).not.toHaveBeenCalled();
  lease.stop();
});

it("keeps pixels during renewal only until the original five-second hard deadline", async () => {
  const {lease,getStoredImage} = setup();
  let resolve!: (value: Blob) => void;
  getStoredImage.mockResolvedValueOnce(jpeg).mockReturnValueOnce(new Promise(done => {resolve=done;}));
  lease.start();
  await vi.advanceTimersByTimeAsync(0);
  const url = lease.snapshot().url;
  await vi.advanceTimersByTimeAsync(4000);
  expect(lease.snapshot()).toMatchObject({url,status:"refreshing"});
  expect(URL.revokeObjectURL).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(999);
  expect(lease.snapshot().url).toBe(url);
  await vi.advanceTimersByTimeAsync(1);
  expect(lease.snapshot()).toEqual({url:null,status:"loading",expanded:false});
  expect(URL.revokeObjectURL).toHaveBeenCalledWith(url);
  resolve(jpeg);
  await vi.advanceTimersByTimeAsync(0);
  expect(lease.snapshot().status).toBe("available");
  // A response at t=5s authorized by a request at t=4s expires at t=9s, never t=10s.
  getStoredImage.mockReturnValue(new Promise(() => {}));
  await vi.advanceTimersByTimeAsync(4000);
  expect(lease.snapshot().url).toBeNull();
  lease.stop();
});

for (const kind of ["unauthorized", "forbidden", "network", "unavailable"] as const) {
  it(`immediately revokes an existing enlarged image on ${kind} renewal failure`, async () => {
    const {lease,getStoredImage,auth} = setup();
    getStoredImage.mockResolvedValueOnce(jpeg).mockRejectedValue(new ApiError(kind, null));
    lease.start();
    await vi.advanceTimersByTimeAsync(0);
    lease.expand();
    const url=lease.snapshot().url;
    await vi.advanceTimersByTimeAsync(4000);
    expect(lease.snapshot()).toEqual({url:null,status:kind === "unauthorized" || kind === "forbidden" ? "unauthorized" : "unavailable",expanded:false});
    expect(URL.revokeObjectURL).toHaveBeenCalledWith(url);
    if (kind === "unauthorized" || kind === "forbidden") expect(auth).toHaveBeenCalledWith(kind);
    lease.stop();
  });
}

it("clears deleted/revoked pixels as soon as a 404 renewal is detected", async () => {
  const {lease,getStoredImage} = setup();
  getStoredImage.mockResolvedValueOnce(jpeg).mockResolvedValue(null);
  lease.start();
  await vi.advanceTimersByTimeAsync(4000);
  expect(lease.snapshot()).toEqual({url:null,status:"unavailable",expanded:false});
  lease.stop();
});

it("does not renew the privacy window on duplicate resume events", async () => {
  const {lease,getStoredImage} = setup();
  getStoredImage.mockResolvedValueOnce(jpeg).mockReturnValue(new Promise(() => {}));
  lease.start();
  await vi.advanceTimersByTimeAsync(3000);
  lease.start();
  expect(getStoredImage).toHaveBeenCalledTimes(1);
  expect(URL.revokeObjectURL).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(2000);
  expect(lease.snapshot().url).toBeNull();
  lease.stop();
});

it("reports retention expiry and discards a pending renewal's late bytes", async () => {
  const {lease,getStoredImage} = setup(175_000);
  let resolve!: (value: Blob) => void;
  getStoredImage.mockResolvedValueOnce(jpeg).mockReturnValueOnce(new Promise(done=>{resolve=done;}));
  lease.start();
  await vi.advanceTimersByTimeAsync(5000);
  expect(lease.snapshot()).toEqual({url:null,status:"expired",expanded:false});
  resolve(jpeg);
  await vi.advanceTimersByTimeAsync(0);
  expect(lease.snapshot().status).toBe("expired");
  expect(URL.createObjectURL).toHaveBeenCalledTimes(1);
});

it("replaces changed bytes only after successful authorization of the same capture", async () => {
  const {lease,getStoredImage} = setup();
  getStoredImage.mockResolvedValueOnce(jpeg).mockResolvedValue(new Blob([new Uint8Array([255,216,255,1])],{type:"image/jpeg"}));
  lease.start();
  await vi.advanceTimersByTimeAsync(0);
  const url=lease.snapshot().url;
  await vi.advanceTimersByTimeAsync(4000);
  expect(lease.snapshot().url).not.toBe(url);
  expect(URL.revokeObjectURL).toHaveBeenCalledWith(url);
  expect(getStoredImage.mock.calls[1][0]).toBe("observation");
  expect(getStoredImage.mock.calls[1][2]).toBe(new Date(now).toISOString());
  lease.stop();
});

it("never associates parallel leases or refreshed captures with one another's bytes", async () => {
  const fetchA=vi.fn().mockResolvedValue(new Blob(["capture A"]));
  const fetchB=vi.fn().mockResolvedValue(new Blob(["capture B"]));
  const captureA=new Date(now).toISOString();
  const captureB=new Date(now-1000).toISOString();
  const expires=new Date(now+3600_000).toISOString();
  const a=new StoredImageLease({getStoredImage:fetchA},"id-a",captureA,expires,true,vi.fn());
  const b=new StoredImageLease({getStoredImage:fetchB},"id-b",captureB,expires,true,vi.fn());
  a.start();b.start();
  await vi.advanceTimersByTimeAsync(0);
  const aUrl=a.snapshot().url, bUrl=b.snapshot().url;
  expect(aUrl).not.toBe(bUrl);
  await vi.advanceTimersByTimeAsync(4000);
  expect(a.snapshot().url).toBe(aUrl);
  expect(b.snapshot().url).toBe(bUrl);
  for(const args of fetchA.mock.calls) expect([args[0],args[2]]).toEqual(["id-a",captureA]);
  for(const args of fetchB.mock.calls) expect([args[0],args[2]]).toEqual(["id-b",captureB]);
  expect(await (URL.createObjectURL as ReturnType<typeof vi.fn>).mock.calls[0][0].text()).toBe("capture A");
  expect(await (URL.createObjectURL as ReturnType<typeof vi.fn>).mock.calls[1][0].text()).toBe("capture B");
  a.stop();b.stop();
});
