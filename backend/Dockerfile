# MediBot backend — Render Free (512 MB RAM, 1 worker).
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    FASTEMBED_CACHE_PATH=/opt/fastembed-cache \
    HF_HUB_OFFLINE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Bake the embedding model into the image so cold starts never download it.
# (HF_HUB_OFFLINE is set for runtime; allow the download during build.)
RUN HF_HUB_OFFLINE=0 python -c "\
from fastembed import TextEmbedding; \
TextEmbedding(model_name='sentence-transformers/all-MiniLM-L6-v2', cache_dir='/opt/fastembed-cache', threads=1)"

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .

RUN useradd --create-home --uid 10001 medibot \
    && chown -R medibot:medibot /app /opt/fastembed-cache
USER medibot

EXPOSE 8000
# Migrations run at boot against Neon, then a single uvicorn worker serves
# HTTP + the in-process ingestion worker thread.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
