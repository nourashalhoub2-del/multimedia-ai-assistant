# Flutter UI redesign (feat/ui-redesign, 2026-11-30)

Interface-only redesign of `frontend/mobile_flutter`. No backend, dashboard or
database change. No new packages.

## What changed

| Area | Before | After |
|---|---|---|
| Assist (before Start) | Long consent panel with four permission rows and paragraphs | Start screen: logo, one line, one large **Start**, **Easy mode** switch, Help |
| Consent | Ticked on every Start | One-time **permission sheet** on the first Start (nothing pre-ticked, camera required); then remembered in memory and editable in **Settings > Privacy** |
| Assist (running) | Scrolling page: framed preview, then Stop, Read text, status cards, image-storage switch, voice panel | **Full-screen camera** with a floating bar: **Read text · Hold to ask · Describe**, red **Stop** below; status chip (Live / Connecting… / Not connected / Local preview active), share menu and Help at the top; warning banner unchanged, placed under the chip |
| Answers | Card inside the scrolling voice panel | Bottom **answer card** ("You asked: …" + answer), **Repeat** and **Close**, swipe down to dismiss, hides after 8 s (stays while TalkBack is on). "Listening…" / "Thinking…" shown on the Ask button |
| Describe (new) | — | One full description of the newest live-stream frame (see below) |
| Detection boxes | 3 dp, always on | 2 dp, **Settings > Show boxes** |
| Settings | Language, a flat list of switches, Test warning, collapsed Advanced | Sections: **Language · Display & accessibility · Warnings · Privacy and consent · Connection · Help** |
| Theme | Light only, colours hard-coded | Tokens for light, dark and high contrast (`lib/theme/app_colors.dart`); **System / Light / Dark**, **High contrast**, **Text size** (Normal / Large / Extra large, multiplies the system scale) |
| Easy mode (new) | — | Huge Ask button (about a quarter of the screen), large labelled Read text / Describe / Stop, labelled Help and share buttons, answers always spoken, haptic tick on every press, text at least Large |

Everything else is unchanged: live stream, wake lock, Hold to ask, Read text,
warnings (sound, vibration, speech, red banner, 3 s expiry), Test warning,
wrong-language message, EN/AR, QR/share, History, Help.

## Describe

Built only from existing owner-only endpoints, called in parallel:

1. `POST /questions` with "Describe what is in front of me." / "صف ما أمامي."
   (both classify as the existing `scene` intent: objects with positions from
   the grounded answer service),
2. `POST /sessions/{id}/read-text` (OCR lines, confidence ≥ 0.5),
3. `GET /sessions/{id}/appearance` (main colours, translated to Arabic in the app).

The "picture" is the newest frame the backend already has from the live
stream. The app does **not** capture a still photo: `LocalCameraSession` is
preview-only by design and `test/privacy_static_test.dart` forbids
`takePicture`; during a live stream LiveKit also owns the camera. Without the
live stream, Describe says it needs the live stream. A part that fails is
skipped; if all parts fail the card says "I can't describe the scene right now".
The question goes through `/questions`, so it appears in History as usual.

**Gallery upload** is not implemented: `image_picker` is not in the offline pub
cache. TODO if wanted later: add `image_picker`, upload through the frame
ingestion contract (dev-only today) and update the privacy static test.

**Settings persistence**: kept in memory until the app closes.
`shared_preferences` is not a dependency (and disk persistence is guarded by
the privacy static test).

## Phone checks (Samsung A51 or similar, real backend + LiveKit)

1. Fresh launch: Assist shows only logo, one line, Start, Easy mode. Press
   Start: the permission sheet opens with nothing ticked and "Allow and start"
   disabled until Camera is ticked. Tick Camera, Microphone, Live stream; start.
2. The camera fills the screen up to the status bar; the chip says **Live**;
   detections show thin boxes. Stop, Read text, Ask and Describe are reachable
   with one thumb and nothing needs scrolling (portrait and landscape).
3. Stop, then Start again: no sheet; the same permissions are used.
4. Hold to ask: the button shows Listening…, then Thinking…; the answer card
   appears with "You asked: …", is spoken, hides after about 8 s; Repeat speaks
   it again; swipe down closes it.
5. Describe (pointing at a labelled object with a sign): one answer with
   objects, "Text: …" and "Main colours: …", spoken. Check it also in History.
6. Warnings: Settings > Warnings > Test warning (sound, vibration, speech);
   during a session the red banner appears under the chip and does not cover
   the controls.
7. Settings > Display & accessibility: Dark, High contrast, Extra large text,
   Show boxes off; return to Assist and check each.
8. Easy mode on the start screen: Start is larger; in session the Ask button
   covers most of the lower half, every press gives a haptic tick, Help shows
   its name, answers are spoken even with Speak answers off.
9. TalkBack on: swipe through Assist — chip, More options, How to use, Read
   text, Hold to ask, Describe, Stop, each with its hint; double tap Hold to ask
   starts and stops recording; a new answer and a warning banner are read
   automatically; the answer card stays until closed.
10. Arabic: the whole layout mirrors (Read text on the right), all labels are
    Arabic, Describe answers in Arabic only when Arabic answers are certified.
11. Settings > Privacy: turn off image storage during a session (status
    message appears); Settings > Connection > Share with dashboard shows the QR.

Screenshots are not committed.
