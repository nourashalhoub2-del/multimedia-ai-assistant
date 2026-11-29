import { useEffect, useRef, useState } from "react";
import { startQrScanning } from "./qrScanning";
export { canScanQr } from "./qrScanning";

export function QrScanner({ onScan, onClose }: {
  onScan: (payload: string) => boolean;
  onClose: () => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const stopRef = useRef<(() => void) | null>(null);
  const [message, setMessage] = useState("Starting camera…");

  useEffect(() => {
    if (!videoRef.current) return;
    const stop = startQrScanning(videoRef.current, onScan, setMessage);
    stopRef.current = stop;
    return stop;
  }, [onScan]);

  function close() {
    stopRef.current?.();
    onClose();
  }

  return (
    <div className="qr-scanner" role="dialog" aria-labelledby="qr-scanner-title">
      <div className="qr-scanner-heading">
        <h2 id="qr-scanner-title">Scan phone QR</h2>
        <button type="button" className="ghost" onClick={close}>Close</button>
      </div>
      <video ref={videoRef} muted playsInline aria-label="QR scanner camera preview" />
      <p className="note" role="status" aria-live="polite">{message}</p>
    </div>
  );
}
