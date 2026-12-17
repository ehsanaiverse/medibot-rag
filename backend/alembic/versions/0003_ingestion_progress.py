"""Ingestion progress: per-job stage and overall percent.

Revision ID: 0003_ingestion_progress
Revises: 0002_document_owner
Create Date: 2026-12-16
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_ingestion_progress"
down_revision = "0002_document_owner"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ingestion_jobs",
        sa.Column("stage", sa.String(16), nullable=False, server_default="queued"),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
    )
    op.execute(
        "UPDATE ingestion_jobs SET stage = 'ready', progress = 100 WHERE status = 'ready'"
    )


def downgrade() -> None:
    op.drop_column("ingestion_jobs", "progress")
    op.drop_column("ingestion_jobs", "stage")
