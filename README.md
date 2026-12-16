# MediBot

Chat with your own medical PDFs. Upload a document, ask questions, and get answers with `[n]` citations back to the source pages.

- **Backend** (`backend/`): FastAPI, Neon Postgres + pgvector, fastembed (ONNX MiniLM), Groq.
- **Frontend** (`frontend/`): Vite, React, TypeScript, Tailwind.

Each browser gets an anonymous ID (stored in `localStorage`, sent as `X-User-Id`). You only see, search and delete your own documents. There are no accounts.

> MediBot is an information tool, not medical advice. Always consult a clinician.

## Run locally

```bash
# Backend (needs Postgres with pgvector, e.g. docker compose up -d in backend/)
cd backend
cp .env.example .env        # set DATABASE_URL and GROQ_API_KEY
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload

# Frontend
cd frontend
cp .env.example .env        # VITE_API_BASE_URL=http://localhost:8000
npm install
npm run dev
```

## Configuration

Backend variables (see `backend/.env.example`): `DATABASE_URL`, `GROQ_API_KEY`, `GROQ_MODEL`, `CORS_ORIGINS`, `WORKER_ENABLED`, `ENVIRONMENT`.

Frontend: `VITE_API_BASE_URL`.

## Deploy

- Backend: Render (Docker), configured by `render.yaml`. Set secrets in the Render dashboard.
- Frontend: any static host (e.g. Vercel). Set `VITE_API_BASE_URL` and add the site origin to the backend's `CORS_ORIGINS`.

See `backend/README.md` for architecture and API details.
