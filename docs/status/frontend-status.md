# Frontend Status

**Audit date:** 2026-11-09 (Asia/Beirut)  
**Scope:** `frontend/mobile_flutter` and `frontend/dashboard`  
**Baseline:** `PROJECT_STATUS.md`, rechecked against source before this increment

## Preservation and source limitations

- The existing legacy Expo changes in `frontend/mobile` are preserved and are not a frontend implementation target.
- The Flutter application is currently untracked in Git. No existing Flutter file is being discarded or reset.
- The Unified Team Document v2, university brief, official 35-capability descriptions, and canonical 74-task plan are not available in the repository or current Git refs. Exact unavailable roadmap descriptions are not inferred here.

## Flutter audit

| Area | Baseline status | Source evidence | Dependency / next action |
|---|---|---|---|
| Navigation | VERIFIED COMPLETE | `lib/navigation/app_shell.dart`; Home, Camera, History, Settings use an `IndexedStack` and labelled `NavigationBar` | Retain state/lifecycle safety as screens become functional |
| Accessibility | VERIFIED COMPLETE for shell | Semantic headings, labelled language controls, 48 dp targets, contrast checks, and 200% text tests | Re-run guidelines for every new consent/camera state; physical TalkBack remains required |
| Localization | VERIFIED COMPLETE for shell | English/Arabic ARB sources, RTL resolution, localized navigation/settings | Every new camera/consent/error string must exist in both ARB files |
| Camera permission | NOT STARTED at baseline | Main Android manifest has no CAMERA permission; config test asserts absence | Add CAMERA only; never add storage or microphone permission for local preview |
| Camera consent | NOT STARTED at baseline | Camera screen is an honest placeholder | Require an explicit in-app agreement before the first camera API call |
| Camera preview | NOT STARTED at baseline | No camera dependency/controller | Add lifecycle-managed local preview with no capture, recording, image stream, upload, or persistence |
| Backend connectivity | NOT STARTED | Main manifest has no INTERNET permission; Settings says unavailable | Wait for authenticated base URL/session contract before adding production networking |
| History | NOT STARTED | Honest placeholder; no client/store | Wait for authorized, session-scoped history contract |
| Session/auth | BLOCKED | No approved create/refresh/revoke/auth header contract exists | Claude Code must deliver and test contract; frontend must not invent tokens or UUID ownership |

## Dashboard audit

| Area | Status | Evidence / dependency |
|---|---|---|
| Accessible responsive shell | VERIFIED COMPLETE | React/Vite/TypeScript static shell builds |
| Backend client | NOT STARTED | No network code; blocked on authenticated session contract |
| LiveKit viewer | BLOCKED | Must wait for authorized viewer token flow and self-hosted LiveKit runtime |
| Session/history/evidence views | BLOCKED | Requires ownership/authorization, pagination, retention, and public evidence contract |
| Automated UI/accessibility tests | NOT STARTED | No dashboard test framework is configured |

## Backend contract dependencies for frontend

Frontend integration must wait for Claude Code to provide an approved and tested contract for:

1. session creation, ownership, expiry, refresh, revocation, and authenticated headers;
2. explicit consent representation and server-side enforcement;
3. LiveKit token issuance with server-derived room/identity and authorized role;
4. session-scoped questions, history, and frame metadata with cross-session denial;
5. retention/deletion behavior and safe public evidence fields;
6. error codes for expired sessions, revoked consent, unavailable services, and retry behavior.

The current draft API accepts caller-provided session IDs and LiveKit identity/room fields. The frontend must not build a production integration around those unsafe details.

## Selected safe increment

**M1-03/M1-04 frontend scope: explicit local camera consent and local preview.**

Acceptance boundaries:

- no camera API call before an explicit user action;
- consent is session-local and can be withdrawn by stopping the preview;
- only Android CAMERA permission is declared;
- rear camera is preferred;
- camera resources are released when the app becomes inactive, the Camera tab is left, or the widget is disposed;
- resuming requires an explicit new start action;
- no picture/video capture, Dart image stream, file write, upload, backend call, LiveKit call, or microphone use;
- localized accessible idle, starting, active, denied, unavailable, and error states;
- automated widget/config tests, followed by real-device verification before claiming the feature complete.

## Current blockers

- Official roadmap/capability source documents are missing.
- All remote/session/dashboard work is blocked on the backend security contract.
- Automated camera tests cannot prove real permission-dialog, lens, lifecycle, orientation, or TalkBack behavior on the Samsung A51.

## Increment result

### Implemented

- Added an explicit, localized camera-consent gate. The camera gateway is not called until the user checks the acknowledgement and presses Start preview.
- Added a rear-camera-preferred, local-only preview using Flutter's `camera` plugin with audio disabled.
- Added stop/withdraw behavior and resource release on tab exit, app inactivity, and widget disposal. App resume never restarts the camera automatically.
- Kept the camera surface deliberately narrow: it exposes no capture, recording, image-stream, file, upload, backend, LiveKit, or microphone operation.
- Added accessible English and Arabic idle, starting, active, permission-denied, restricted, unavailable, and error states.
- Declared Android CAMERA permission and explicitly removed microphone and legacy storage permissions contributed transitively by the plugin.

### Status after implementation

| Scope | Status | Evidence | Remaining verification |
|---|---|---|---|
| M1-03 camera consent/permission frontend scope | PARTIAL | Consent widget tests and Android configuration tests pass; no camera gateway call occurs before explicit consent | Verify the Android permission prompt, deny/retry/settings behavior, and consent wording with TalkBack on a physical device |
| M1-04 local camera preview frontend scope | PARTIAL | Local-only controller and lifecycle tests pass; generated debug manifest contains CAMERA and contains no microphone/storage permission | Complete APK packaging and verify lens, orientation, tab/app lifecycle, RTL, large text, and TalkBack on the Samsung A51 |
| Remote streaming/media transfer | BLOCKED | Intentionally absent | Wait for Claude Code's tested session authentication, authorization, and consent enforcement |
| Dashboard integration | BLOCKED | Dashboard remains a static accessible shell | Wait for the approved authenticated frontend contract |

### Verification results

- `flutter analyze`: **PASS** — `No issues found! (ran in 7.9s)`.
- `flutter test`: **PASS** — 26 tests passed, 0 failed.
- `npm run build` in `frontend/dashboard`: **PASS** — Vite 8.3.6 built 16 modules in 276 ms.
- `flutter build apk --debug`: **NOT VERIFIED / local build blocked** — two bounded attempts reached Gradle `assembleDebug`; both stopped producing output after Android resource linking and were interrupted without an error result. The existing APK predates the final permission hardening and is not counted as evidence.
- Generated debug merged-manifest inspection: CAMERA, debug INTERNET, ACCESS_NETWORK_STATE, and the app dynamic-receiver permission are present; RECORD_AUDIO, READ_EXTERNAL_STORAGE, WRITE_EXTERNAL_STORAGE, and READ_MEDIA permissions are absent.
- Physical-device camera behavior: **NOT VERIFIED** in this increment.

### Next frontend action

Resolve or isolate the local Gradle packaging stall, rebuild the debug APK, inspect its packaged permissions, and perform the consent/permission/preview/lifecycle/accessibility matrix on the Samsung A51. Do not begin streaming or backend media integration until the protected session contract is approved and tested.

## Session-auth frontend follow-up — 2026-11-09

The proposed v0.2 contract and its backend implementation were inspected directly. The implementation server-generates session IDs, returns an opaque owner token once, stores only its hash, binds scoped routes to the credential session and role, and returns the documented 401/403 errors.

### Implemented frontend contract slice

- Flutter calls `POST /api/v1/sessions` before touching camera hardware and sends separate camera, microphone and live-stream choices plus `media_persistence: false`.
- The session ID is accepted only from the server response; the Flutter application has no UUID/session-ID generator.
- The owner credential is retained only in the camera screen's in-memory state. It is never logged, persisted, placed in a URL, or passed to dashboard code.
- Consent replacement and session end send `Authorization: Bearer <owner token>`.
- Stopping, leaving the tab, app inactivity, widget disposal, or camera initialization failure stops the local camera first, then attempts `PUT /consent` with all media false and `POST /end`.
- Every 401 is treated as credential loss and returns to the consent/start flow. 403 is a distinct forbidden state. 429 honors `Retry-After` without automatic retry; capacity and unavailable responses have distinct safe UI states.
- The server-provided credential expiry schedules an in-memory timer; expiry stops the preview locally and drops the owner credential even when no API request is in flight.
- The backend URL is supplied by `VIEWSENSE_API_BASE_URL`; absent or invalid configuration fails closed before camera initialization.
- Debug Android builds permit LAN HTTP for development. Release/profile manifests do not opt into cleartext traffic.

### Deliberately not implemented

- No LiveKit token request, media upload, image stream, recording, microphone activation, or remote media transfer.
- No dashboard credential entry or pairing mechanism. D2 remains open, and no owner credential is exposed to the dashboard.
- No session persistence across application restarts; this avoids plaintext token storage while D7 remains open.

### Decision blockers

- D2: dashboard viewer-credential delivery.
- D5: approval of consent wording and `policy_version`; current `2026-11-draft` UI is development-only.
- D6/D9/D10/D12: server-side LiveKit revocation, retention, viewer audio policy, and protected frame ingestion.
- D7: durable session/consent persistence. Backend restart currently invalidates credentials and is handled as 401.

### Follow-up verification

- `flutter analyze`: **PASS** — final run: `No issues found! (ran in 1.9s)`.
- `flutter test`: **PASS** — final run: 37 passed, 0 failed.
- Focused camera/session suite: **PASS** — 14 passed, 0 failed.
- Dashboard `npm run build`: **PASS** — TypeScript check and Vite 8.3.6 build; 16 modules transformed in 369 ms.
- Backend audit verification only: **PASS** — 332 passed, 17 skipped, 1 third-party deprecation warning in 10.54 s. No backend file was changed by this frontend increment.
- Generated merged debug manifest: INTERNET, CAMERA, camera feature, ACCESS_NETWORK_STATE and app dynamic-receiver permission present; cleartext enabled for debug development only; microphone and storage permissions absent.
- `flutter build apk --debug --no-pub`: **BLOCKED** — the build repeatedly reached Gradle `assembleDebug`, generated fresh resource/dex intermediates, then parked its build workers without producing a new APK. Two Gradle daemons were stopped non-destructively and one final retry reproduced the wait. A read-only JVM dump confirmed parked Gradle build workers. The remaining APK is stale (`2026-11-09 21:50:22`, 193,593,421 bytes) and is not accepted as evidence.
- Physical-device session/camera verification: **NOT VERIFIED** because no fresh APK was produced.

