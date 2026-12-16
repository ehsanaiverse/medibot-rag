"""Per-user documents: owner_id column, dedupe per owner instead of globally.

Existing rows are backfilled to owner 'legacy', which no client UUID can
match, so they become invisible (but not destroyed).

Revision ID: 0002_document_owner
Revises: 0001_initial
Create Date: 2026-12-16
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_document_owner"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("owner_id", sa.String(64), nullable=False, server_default="legacy"),
    )
    op.alter_column("documents", "owner_id", server_default=None)
    op.create_index("ix_documents_owner_id", "documents", ["owner_id"])
    # 0001 created an unnamed UNIQUE(sha256); Postgres names it documents_sha256_key.
    op.drop_constraint("documents_sha256_key", "documents", type_="unique")
    op.create_unique_constraint(
        "uq_documents_owner_sha256", "documents", ["owner_id", "sha256"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_documents_owner_sha256", "documents", type_="unique")
    op.create_unique_constraint("documents_sha256_key", "documents", ["sha256"])
    op.drop_index("ix_documents_owner_id", table_name="documents")
    op.drop_column("documents", "owner_id")
