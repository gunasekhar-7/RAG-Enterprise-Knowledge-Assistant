"""add_document_lifecycle_fields

Revision ID: b12620ce31cd
Revises: f40e08789322
Create Date: 2026-10-13 14:46:43.986979

This migration adds lifecycle tracking fields to the documents table:
- status default changed to 'queued'
- processing_started_at: when processing begins
- processing_completed_at: when processing ends (success or failure)
- error_message: sanitized error for frontend display
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b12620ce31cd'
down_revision: Union[str, Sequence[str], None] = 'f40e08789322'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Add new columns
    op.add_column(
        "documents",
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("processing_completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "documents",
        sa.Column("error_message", sa.Text(), nullable=True),
    )
    
    # Update default status to 'queued'
    op.alter_column("documents", "status", server_default="queued")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("documents", "error_message")
    op.drop_column("documents", "processing_completed_at")
    op.drop_column("documents", "processing_started_at")
    op.alter_column("documents", "status", server_default=None)
