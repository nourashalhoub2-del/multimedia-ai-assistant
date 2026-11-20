# ViewSense dashboard

React + Vite + TypeScript read-only dashboard for ViewSense. It connects to the
backend with a **viewer credential** issued by the session owner and shows
session status, consent, an evidence timeline (observation search), questions
and answers with uncertainty, and the backend's AI capabilities. It never shows
video (live streaming is disabled) and never stores the credential.

## Requirements

- Node.js 22.12 or newer (verified with Node.js 22.19)
- npm 10 or newer

## Install

```powershell
Set-Location frontend/dashboard   # from the repository root
npm.cmd install
```

## Configure

Copy `.env.example` to `.env.local`:

```powershell
Copy-Item -LiteralPath ".env.example" -Destination ".env.local"
```

`VITE_API_BASE_URL` pre-fills the backend address in the connect form (it can be
changed in the UI). The backend must list the dashboard origin in `CORS_ORIGINS`.
Variables prefixed with `VITE_` are public browser configuration, so never store
API keys or secrets in them.

## Run locally

```powershell
npm.cmd run dev
```

Open the local URL printed by Vite, normally `http://localhost:5173`.

## Type-check and build

```powershell
npm.cmd run typecheck
npm.cmd run build
```

Preview the production build locally:

```powershell
npm.cmd run preview
```

## Current scope

Included:

- Connect form (backend address, session ID, viewer credential; the credential is kept in memory only, never in URLs or storage)
- Layout (top to bottom): compact header (Connected/Disconnected, expiry, auto-refresh, Disconnect) → large live monitor with detection/OCR boxes + "Latest" panel → questions & answers → evidence timeline → collapsed **Advanced** (capabilities, session/backend status, operator message, evidence frames, metrics)
- Evidence timeline: server-side object/text search, order, paging; consecutive identical rows grouped ("No objects (×N)"); OCR cadence skips shown in grey ("skipped (read every 5 s)"), only failures in red; RTL-safe Arabic text
- Questions and answers with uncertainty level (reason in tooltip); paging and search
- Auto-refresh every 5 s by default (active sessions, visible tab only; can be turned off); request cancellation; expired-credential handling
- Visual system shared with the phone app: light background, navy primary, teal accent, red only for errors/stop

Not implemented:

- LiveKit video (streaming disabled by design)
- Arabic UI strings (Arabic content is rendered correctly)
- Automated browser tests

## Manual verification

- Desktop layout passed: the ViewSense header and foundation label were aligned,
  the empty-state card was centered and fully visible, text wrapped without
  visible overlap or clipping, and no horizontal scrollbar was visible.
- Reduced-width layout partially passed from screenshots: text remained
  readable with no visible overlap, and the foundation label stacked below the
  brand. The screenshots did not establish an exact 360-500 CSS-pixel viewport,
  so exact-width verification remains pending.
- Browser zoom at 200%: pending.
- Keyboard skip link partially passed: pressing `Tab` revealed `Skip to main
  content` with a visible focus outline, and pressing `Enter` scrolled toward
  the main content.
- The skip target now has `tabIndex={-1}` and a visible teal focus outline so
  fragment activation can move keyboard focus to the main landmark. A
  post-fix browser observation of focus transfer remains pending because the
  available browser automation could not safely identify the active tab URL.

Sprint 1 review checks on 2026-11-08:

- Passed: TypeScript (`npm.cmd run typecheck`).
- Passed: production build (`npm.cmd run build`), with 16 modules transformed.
