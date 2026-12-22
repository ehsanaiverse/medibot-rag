"""Contextual header column + full-text index over header + content.

Phase 3: each chunk stores a deterministic context header (document
title, page, section heading, table labels) used for embedding and
keyword search. Existing chunks keep NULL (search falls back to content
alone) until their document is re-uploaded. The FTS GIN index moves
from content alone to coalesce(context_header,'') || ' ' || content,
matching the expression retrieval.py queries with. Postgres-only index;
the column itself is added everywhere.

Revision ID: 0005_chunk_context_header
Revises: 0004_chunk_fts_index
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_chunk_context_header"
down_revision = "0004_chunk_fts_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chunks", sa.Column("context_header", sa.Text(), nullable=True))
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP INDEX IF EXISTS ix_chunks_content_fts")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_chunks_search_fts "
        "ON chunks USING gin (to_tsvector('english', "
        "coalesce(context_header, '') || ' ' || content))"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_chunks_search_fts")
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_chunks_content_fts "
            "ON chunks USING gin (to_tsvector('english', content))"
        )
    op.drop_column("chunks", "context_header")
