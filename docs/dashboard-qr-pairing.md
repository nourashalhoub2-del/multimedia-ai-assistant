# Dashboard QR pairing compatibility

The old scanner required both `navigator.mediaDevices.getUserMedia` and
`globalThis.BarcodeDetector`. It exited before requesting the camera whenever
either was missing. Desktop Chrome on Windows can provide webcam access without
a usable native BarcodeDetector QR implementation; that API is not a portable
camera-capability check. Native construction/detection errors also lacked a
decoder fallback.

The dashboard now prefers native QR detection when available (checking supported
formats if exposed), and falls back to bundled `jsqr` **1.4.0** when the API is
absent, lacks QR support, or fails. jsQR is free, Apache-2.0 licensed, has no
dependencies and includes TypeScript declarations. No existing dashboard
dependency supplied a QR decoder. Its addition was reported before installation.

Frames are decoded locally from an in-memory canvas, bounded to a 960-pixel
longest edge, every 150 ms. No QR data or camera frames go to a decoding service,
URL, log or browser storage. Both pairing fields are populated only after the
existing session UUID and credential validation passes. Press **Connect** to use
the existing authenticated connection flow; server expiration, revocation and
session authorization remain authoritative.

Accepted scans stop all webcam tracks immediately. Close, scanner unmount,
connection and disconnect also stop scanning. Late permission grants stop their
tracks, late native detection results are ignored, and playback failures release
the camera. Camera access still requires HTTPS or localhost and user permission.

Focused tests cover local and native decoding paths, unsupported native formats,
constructor/detection failures, invalid payload retries, field population,
cleanup, late results/grants, denied permission and playback failure.
Physical Windows Chrome webcam pairing **passed**, as reported by the operator
for this checkpoint.

Validation: focused scanner/pairing selection **19 passed**; complete dashboard
suite **133 passed**. TypeScript and Vite production build passed, with the
existing large-chunk warning. `git diff --check` passed.

Checkpoint: `fix/dashboard-qr-pairing`. Saves the validated scanner, jsQR manifests,
tests and documentation. No functionality changes or additional tests were made
for checkpoint saving; the 133-test result is from completed validation.
Credentials, private images, logs, models, `.env` and `tmp/` are excluded.
No merge or push is performed.

No AI, streaming, image storage or privacy policy functionality was changed.
