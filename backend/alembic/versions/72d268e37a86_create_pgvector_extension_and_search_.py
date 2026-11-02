"""Add full-text search indexes for document_chunks

Revision ID: 72d268e37a86
Revises: 74536799dfe7
Create Date: 2026-10-12 17:17:11.207698

This migration adds full-text search capabilities to document_chunks:
- Adds search_vector tsvector column (generated from text)
- Creates GIN index for full-text search

Note: pgvector extension, HNSW index, and tenant/document index are created
in earlier migrations (initial and vector_dim migrations).
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '72d268e37a86'
down_revision: Union[str, Sequence[str], None] = '74536799dfe7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add full-text search column and GIN index."""
    # Add Full-Text Search column
    op.execute(
        "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS search_vector tsvector "
        "GENERATED ALWAYS AS (to_tsvector('english', text)) STORED"
    )
    
    # Create GIN index on search_vector for full-text search
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_chunks_search_vector "
        "ON document_chunks USING gin(search_vector)"
    )


def downgrade() -> None:
    """Downgrade schema."""
    # Drop GIN index
    op.execute("DROP INDEX IF EXISTS idx_chunks_search_vector")
    
    # Drop the search_vector column
    op.execute("ALTER TABLE document_chunks DROP COLUMN IF EXISTS search_vector")
