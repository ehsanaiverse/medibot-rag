# MediBot Frontend (Next.js)

Professional chat UI for MediBot: streaming answers with page-level citations,
a documents panel, and a token-guarded admin page for PDF upload/delete.
Visitors can only ask questions; document management is admin-only.

## Stack

- Next.js (App Router) + TypeScript + Tailwind CSS
- Talks to the FastAPI backend in `../backend` over HTTP/SSE
- No secrets in the frontend. The admin token is pasted by the admin at
  runtime, kept in `sessionStorage` only, and sent as `X-Admin-Token`.

## Local run

Prerequisites: Node 20+ and the backend running (see `../backend/README.md`).

```bash
cd frontend
npm install
cp .env.example .env.local   # NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
npm run dev                  # http://localhost:3000
```

Other scripts: `npm run build`, `npm run start`, `npm run lint`,
`npm run typecheck`.

## How it talks to the backend

Base URL comes from `NEXT_PUBLIC_API_BASE_URL` (default
`http://localhost:8000`). Endpoints used, exactly as defined in
`backend/app/schemas.py` and `backend/app/routers/`:

| Endpoint | Used for |
|---|---|
| `POST /api/chat/stream` | Streaming answer (SSE events: `citations`, `token`, `done`, `error`) |
| `GET /api/documents` | Ready documents in the sidebar |
| `POST /api/admin/documents` | Admin PDF upload (202, background ingestion) |
| `GET /api/admin/documents/{id}` | Ingestion status polling |
| `DELETE /api/admin/documents/{id}` | Admin delete (with confirmation) |

Conversation history is kept in the browser (`localStorage`) and the last
10 messages are sent with each question; the backend itself is stateless.
Answers are rendered as safe React text (paragraphs, bullets, bold,
`[n]` citation markers) — model output is never injected as raw HTML.

The free backend sleeps when idle, so the first answer can take up to a
minute; the UI shows a "waking up" notice if the first stream event is slow.

## Manual test checklist (Ehsan)

1. Start the backend locally (backend README: docker compose Postgres,
   migrations, uvicorn on port 8000) with a real `GROQ_API_KEY` and
   `ADMIN_TOKEN` in `backend/.env`.
2. Start the frontend (`npm run dev`) and open http://localhost:3000.
   With no documents loaded, the sidebar shows the empty state.
3. Open **Admin: manage documents**, paste the same `ADMIN_TOKEN`, save it.
4. Upload a medical PDF. Status should move `pending/processing → ready`;
   the document then appears in the sidebar with page/passage counts.
5. Back in chat, ask a question the PDF answers. Tokens should stream in,
   `[1]` markers should appear in the text, and the Sources list should show
   the document, page, and an expandable excerpt.
6. Ask something unrelated to the documents: MediBot should honestly say it
   has no matching information instead of inventing an answer.
7. Test Stop during a long answer, Clear chat, and a follow-up question that
   depends on the previous one (history).
8. In admin, delete the document (confirmation dialog), then ask the same
   question again — it must no longer answer from the deleted document.
9. Resize to a phone width: the documents panel becomes a drawer via the
   menu button; chat and composer stay usable.
10. Stop the backend and reload: the UI still loads and shows graceful
    backend-unreachable errors instead of crashing.

## Deployment (later — not yet)

Planned: Vercel Hobby for this frontend, Render Free for the backend,
Neon Postgres for data. When that phase starts:

- Set `NEXT_PUBLIC_API_BASE_URL` in Vercel to the Render backend URL
  (no trailing slash) and redeploy.
- Set `CORS_ORIGINS` on the backend (Render dashboard) to the Vercel
  origin, e.g. `https://your-app.vercel.app`.
- Vercel Hobby is personal/non-commercial use only — fine for this
  portfolio demo; revisit if MediBot ever becomes a product.
