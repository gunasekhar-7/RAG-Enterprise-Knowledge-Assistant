"""add_embedding_model_metadata_to_chunks

Revision ID: 19f0aaf97f2d
Revises: b12620ce31cd
Create Date: 2026-10-13 17:03:42.032765

This migration adds embedding model metadata fields to the document_chunks table:
- embedding_model: stores the name of the embedding model used
- embedding_dimension: stores the dimension of the embedding vector
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '19f0aaf97f2d'
down_revision: Union[str, Sequence[str], None] = 'b12620ce31cd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Add embedding model metadata columns
    op.add_column(
        "document_chunks",
        sa.Column("embedding_model", sa.String(), nullable=True),
    )
    op.add_column(
        "document_chunks",
        sa.Column("embedding_dimension", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("document_chunks", "embedding_dimension")
    op.drop_column("document_chunks", "embedding_model")
