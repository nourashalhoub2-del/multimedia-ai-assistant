import { useEffect, useRef, useState } from "react";

type DetectedBarcode = { rawValue: string };
type BarcodeDetectorLike = {
  detect(source: HTMLVideoElement): Promise<DetectedBarcode[]>;
};
type BarcodeDetectorConstructor = new (options: { formats: string[] }) => BarcodeDetectorLike;

function barcodeDetectorConstructor(): BarcodeDetectorConstructor | null {
  return (globalThis as typeof globalThis & { BarcodeDetector?: BarcodeDetectorConstructor })
    .BarcodeDetector ?? null;
}

export function canScanQr(): boolean {
  return Boolean(barcodeDetectorConstructor() && navigator.mediaDevices?.getUserMedia);
}

export function QrScanner({
  onScan,
  onClose,
}: {
  onScan: (payload: string) => boolean;
  onClose: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [message, setMessage] = useState("Starting camera…");

  useEffect(() => {
    const Detector = barcodeDetectorConstructor();
    if (!Detector || !navigator.mediaDevices?.getUserMedia) {
      setMessage("QR scanning is not supported by this browser. Use Paste both instead.");
      return;
    }
    let stopped = false;
    let frame = 0;
    let stream: MediaStream | null = null;
    const detector = new Detector({ formats: ["qr_code"] });

    async function scan() {
      const video = videoRef.current;
      if (stopped || !video) return;
      if (video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
        try {
          const codes = await detector.detect(video);
          const payload = codes.find((code) => code.rawValue)?.rawValue;
          if (payload) {
            if (onScan(payload)) return;
            setMessage("That QR code does not contain viewer access. Try another code.");
          } else {
            setMessage("Point the webcam at the QR code shown on the phone.");
          }
        } catch {
          setMessage("Could not read the QR code. Hold it steady and try again.");
        }
      }
      if (!stopped) frame = requestAnimationFrame(() => void scan());
    }

    void navigator.mediaDevices
      .getUserMedia({ video: { facingMode: "environment" }, audio: false })
      .then((nextStream) => {
        if (stopped) {
          nextStream.getTracks().forEach((track) => track.stop());
          return;
        }
        stream = nextStream;
        const video = videoRef.current;
        if (!video) return;
        video.srcObject = nextStream;
        return video.play().then(() => scan());
      })
      .catch(() => setMessage("Camera access was unavailable. Use Paste both instead."));

    return () => {
      stopped = true;
      cancelAnimationFrame(frame);
      stream?.getTracks().forEach((track) => track.stop());
      if (videoRef.current) videoRef.current.srcObject = null;
    };
  }, [onScan]);

  return (
    <div className="qr-scanner" role="dialog" aria-labelledby="qr-scanner-title">
      <div className="qr-scanner-heading">
        <h2 id="qr-scanner-title">Scan phone QR</h2>
        <button type="button" className="ghost" onClick={onClose}>Close</button>
      </div>
      <video ref={videoRef} muted playsInline aria-label="QR scanner camera preview" />
      <p className="note" role="status" aria-live="polite">{message}</p>
    </div>
  );
}
