import jsQR from "jsqr";

type Detector = { detect(video: HTMLVideoElement): Promise<{ rawValue: string }[]> };
type DetectorConstructor = {
  new(options: { formats: string[] }): Detector;
  getSupportedFormats?: () => Promise<string[]>;
};

export function canScanQr(): boolean {
  return Boolean(globalThis.navigator?.mediaDevices?.getUserMedia);
}

/** Frames and decoded contents stay in memory in this tab. */
export function startQrScanning(
  video: HTMLVideoElement,
  onScan: (payload: string) => boolean,
  onMessage: (message: string) => void,
): () => void {
  let stopped = false;
  let stream: MediaStream | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let detector: Detector | null = null;
  let canvas: HTMLCanvasElement | null = null;

  function stop() {
    stopped = true;
    clearTimeout(timer);
    stream?.getTracks().forEach(track => track.stop());
    stream = null;
    video.srcObject = null;
    if (canvas) canvas.width = canvas.height = 0;
  }

  function decodeLocally(): string | undefined {
    canvas ??= document.createElement("canvas");
    const scale = Math.min(1, 960 / Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    const context = canvas.getContext("2d", { willReadFrequently: true });
    if (!context || !canvas.width || !canvas.height) return;
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    const image = context.getImageData(0, 0, canvas.width, canvas.height);
    return jsQR(image.data, image.width, image.height)?.data;
  }

  async function scan() {
    if (stopped) return;
    if (video.readyState >= 2) {
      try {
        let payload: string | undefined;
        if (detector) {
          try {
            payload = (await detector.detect(video)).find(code => code.rawValue)?.rawValue;
          } catch {
            detector = null;
          }
        }
        if (stopped) return;
        if (!detector) payload = decodeLocally();
        if (payload && onScan(payload)) { stop(); return; }
        onMessage(payload
          ? "That QR code does not contain valid viewer access. Try another code."
          : "Point the webcam at the QR code shown on the phone.");
      } catch {
        if (!stopped) onMessage("Could not read the QR code. Hold it steady and try again.");
      }
    }
    if (!stopped) timer = setTimeout(() => void scan(), 150);
  }

  async function start() {
    if (!canScanQr()) {
      onMessage("Camera scanning requires HTTPS or localhost and camera access. Use Paste both instead.");
      return;
    }
    try {
      const Constructor = (globalThis as typeof globalThis & { BarcodeDetector?: DetectorConstructor }).BarcodeDetector;
      if (Constructor) {
        try {
          const formats = await Constructor.getSupportedFormats?.();
          if (!formats || formats.includes("qr_code")) detector = new Constructor({ formats: ["qr_code"] });
        } catch { /* Use the bundled local decoder. */ }
      }
      if (stopped) return;
      const acquired = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
      if (stopped) { acquired.getTracks().forEach(track => track.stop()); return; }
      stream = acquired;
      video.srcObject = stream;
      await video.play();
      if (!stopped) void scan();
    } catch {
      if (!stopped) {
        stop();
        onMessage("Camera access was unavailable. Use Paste both instead.");
      }
    }
  }
  void start();
  return stop;
}
