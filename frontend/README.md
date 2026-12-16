# MediBot Frontend

Vite + React + TypeScript + Tailwind chat UI for the MediBot backend.

- Streaming answers (SSE) with `[n]` citations and a sources list
- Attach a PDF in the composer; status polling until indexed; delete with confirmation
- Multiple local chats (localStorage); the last 10 messages are sent as history
- Stop / Clear, "waking up" notice for the sleeping free backend
- Light/dark theme, collapsible sidebar, mobile drawer
- Model output is rendered as React text nodes only (no raw HTML)

Each browser gets an anonymous UUID (`localStorage`), sent as `X-User-Id`. You only see your own documents. Clearing site data creates a new identity; the old documents become unreachable.

## Run

```bash
cd frontend
cp .env.example .env.local   # VITE_API_BASE_URL (no trailing slash)
npm install
npm run dev                  # http://localhost:5173
```

The backend's `CORS_ORIGINS` must include the frontend origin.

## Scripts

`npm run dev`, `npm run build` (typecheck + bundle to `dist/`), `npm run lint`, `npm run typecheck`.

## Deploy

Any static host. On Vercel set the root directory to `frontend`, add `VITE_API_BASE_URL`, and keep `vercel.json` (SPA rewrite).
