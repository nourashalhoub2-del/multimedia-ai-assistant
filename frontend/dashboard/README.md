# ViewSense dashboard

Week 1 React + Vite + TypeScript foundation for the ViewSense dashboard. This
scaffold contains an accessible responsive shell and an honest empty state. It
does not yet connect to LiveKit or any backend endpoint.

## Requirements

- Node.js 22.12 or newer (verified with Node.js 22.19)
- npm 10 or newer

## Install

```powershell
Set-Location "C:\Users\user\Documents\ChatGPT\multimedia project\multimedia-ai-assistant\frontend\dashboard"
npm.cmd install
```

## Configure

Copy `.env.example` to `.env.local`:

```powershell
Copy-Item -LiteralPath ".env.example" -Destination ".env.local"
```

`VITE_API_BASE_URL` is reserved for future browser API integration. The current
scaffold does not make network requests. Variables prefixed with `VITE_` are
public browser configuration, so never store API keys or secrets in them.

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

- Semantic header and main landmarks
- Keyboard-accessible skip link
- Responsive cream, navy, and teal ViewSense shell
- Honest empty state for unconnected dashboard functionality

Not implemented:

- LiveKit or camera feeds
- Frame timelines
- Questions or answers
- Session history
- API integration
- Navigation to additional pages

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
