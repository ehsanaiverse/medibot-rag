"""Keyword (full-text) index on chunk content for hybrid retrieval.

Expression GIN index over to_tsvector('english', content), matching the
expression retrieval.py queries with. No new column: the tsvector is
derived from content, so ingestion needs no change and existing chunks
are indexed by this migration alone. Postgres-only; SQLite tests use the
in-Python BM25 fallback and skip it.

Revision ID: 0004_chunk_fts_index
Revises: 0003_ingestion_progress
Create Date: 2026-12-22
"""

from alembic import op

revision = "0004_chunk_fts_index"
down_revision = "0003_ingestion_progress"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chunks_content_fts "
        "ON chunks USING gin (to_tsvector('english', content))"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP INDEX IF EXISTS ix_chunks_content_fts")
