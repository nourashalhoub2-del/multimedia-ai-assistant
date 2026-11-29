import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import jsQR from "jsqr";
import { canScanQr, startQrScanning } from "./qrScanning";
import { validatedCombinedValues } from "./connectForm";

vi.mock("jsqr", () => ({ default: vi.fn() }));
const payload = "123e4567-e89b-42d3-a456-426614174000 vs_viewer_credential_abcdefghijklmnopqrst";

function setup() {
  const stopTrack = vi.fn();
  const stream = { getTracks: () => [{ stop: stopTrack }] } as unknown as MediaStream;
  const getUserMedia = vi.fn().mockResolvedValue(stream);
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
  const data = new Uint8ClampedArray(16);
  const context = { drawImage: vi.fn(), getImageData: vi.fn(() => ({ data, width: 2, height: 2 })) };
  const canvas = { width: 0, height: 0, getContext: vi.fn(() => context) };
  const createElement = vi.fn(() => canvas);
  vi.stubGlobal("document", { createElement });
  const video = { readyState: 2, videoWidth: 1920, videoHeight: 1080, srcObject: null,
    play: vi.fn().mockResolvedValue(undefined) } as unknown as HTMLVideoElement;
  const onScan = vi.fn((text: string) => Boolean(validatedCombinedValues(text)));
  const onMessage = vi.fn();
  return { video, onScan, onMessage, stopTrack, getUserMedia, stream, canvas, context, data, createElement };
}
async function flush() { await vi.advanceTimersByTimeAsync(0); }
beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("BarcodeDetector", undefined);
  vi.mocked(jsQR).mockReset();
  vi.mocked(jsQR).mockReturnValue({ data: payload } as ReturnType<typeof jsQR>);
});
afterEach(() => { vi.clearAllTimers(); vi.useRealTimers(); vi.unstubAllGlobals(); });

describe("local QR scanning", () => {
  it("decodes on desktop without BarcodeDetector, fills both values and stops the camera", async () => {
    const s = setup();
    expect(canScanQr()).toBe(true);
    startQrScanning(s.video, s.onScan, s.onMessage);
    await flush();
    expect(jsQR).toHaveBeenCalledWith(s.data, 2, 2);
    expect(s.context.drawImage).toHaveBeenCalledWith(s.video, 0, 0, 960, 540);
    expect(s.onScan).toHaveBeenCalledWith(payload);
    expect(s.stopTrack).toHaveBeenCalledTimes(1);
    expect(s.video.srcObject).toBeNull();
    expect(s.canvas.width).toBe(0);
    expect(vi.getTimerCount()).toBe(0);
  });

  it("prefers native QR detection when supported", async () => {
    const s = setup();
    const detect = vi.fn().mockResolvedValue([{ rawValue: payload }]);
    vi.stubGlobal("BarcodeDetector", class {
      static getSupportedFormats = vi.fn().mockResolvedValue(["qr_code"]);
      detect = detect;
    });
    startQrScanning(s.video, s.onScan, s.onMessage);
    await flush();
    expect(detect).toHaveBeenCalledWith(s.video);
    expect(jsQR).not.toHaveBeenCalled();
    expect(s.stopTrack).toHaveBeenCalledOnce();
  });

  it.each(["formats", "constructor", "detect"])("falls back when native %s is unusable", async failure => {
    const s = setup();
    vi.stubGlobal("BarcodeDetector", class {
      static getSupportedFormats = vi.fn().mockResolvedValue(failure === "formats" ? ["ean_13"] : ["qr_code"]);
      constructor() { if (failure === "constructor") throw new Error("unsupported"); }
      detect = vi.fn().mockRejectedValue(new Error("unsupported"));
    });
    startQrScanning(s.video, s.onScan, s.onMessage);
    await flush();
    expect(jsQR).toHaveBeenCalledOnce();
    expect(s.onScan).toHaveBeenCalledWith(payload);
    expect(s.stopTrack).toHaveBeenCalledOnce();
  });

  it("keeps scanning after invalid access and stops on close/unmount/disconnect cleanup", async () => {
    const s = setup();
    vi.mocked(jsQR).mockReturnValue({ data: "invalid access" } as ReturnType<typeof jsQR>);
    const stop = startQrScanning(s.video, s.onScan, s.onMessage);
    await flush();
    expect(s.stopTrack).not.toHaveBeenCalled();
    expect(s.onMessage).toHaveBeenCalledWith(expect.stringContaining("valid viewer access"));
    await vi.advanceTimersByTimeAsync(150);
    expect(jsQR).toHaveBeenCalledTimes(2);
    stop(); stop();
    expect(s.stopTrack).toHaveBeenCalledOnce();
    expect(s.video.srcObject).toBeNull();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("stops a stream granted after closing without starting video", async () => {
    const s = setup();
    let resolve!: (value: MediaStream) => void;
    s.getUserMedia.mockReturnValue(new Promise(done => { resolve = done; }));
    const stop = startQrScanning(s.video, s.onScan, s.onMessage);
    stop();
    resolve(s.stream);
    await flush();
    expect(s.stopTrack).toHaveBeenCalledOnce();
    expect(s.video.play).not.toHaveBeenCalled();
    expect(s.onScan).not.toHaveBeenCalled();
  });

  it("discards native results arriving after close", async () => {
    const s = setup();
    let resolve!: (codes: {rawValue: string}[]) => void;
    vi.stubGlobal("BarcodeDetector", class { detect = () => new Promise<{rawValue: string}[]>(done => { resolve = done; }); });
    const stop = startQrScanning(s.video, s.onScan, s.onMessage);
    await flush();
    stop(); resolve([{ rawValue: payload }]);
    await flush();
    expect(s.onScan).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("releases the camera on playback failure and handles denied permission", async () => {
    const s = setup();
    vi.mocked(s.video.play).mockRejectedValue(new Error("playback"));
    startQrScanning(s.video, s.onScan, s.onMessage);
    await flush();
    expect(s.stopTrack).toHaveBeenCalledOnce();
    expect(s.onMessage).toHaveBeenCalledWith(expect.stringContaining("Camera access"));
    s.getUserMedia.mockRejectedValue(new Error("denied"));
    startQrScanning(s.video, s.onScan, s.onMessage);
    await flush();
    expect(s.onScan).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });
});
