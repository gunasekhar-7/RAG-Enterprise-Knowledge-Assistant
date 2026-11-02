"""Change vector dimension from 384 to 1536

Revision ID: 20261011_change_vector_dim
Revises: dc292c986976
Create Date: 2026-10-11

This migration changes the pgvector embedding column from dimension 384 to 1536
to match the OpenAI text-embedding-3-small model.

IMPORTANT: This migration does NOT convert existing 384-dimensional vectors to
1536 dimensions. Existing embeddings must be re-generated from the original
chunk text using the new embedding model. The migration:

1. Adds a new column `embedding_new` with dimension 1536
2. Migrates existing data by setting `embedding_new` to NULL (requiring re-embedding)
3. Drops the old `embedding` column
4. Renames `embedding_new` to `embedding`

To re-embed existing documents after migration:
- Run the document processing pipeline for each document
- Or use a backfill script that re-processes chunks with the new embedder
"""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

# revision identifiers, used by Alembic.
revision = "20261011_change_vector_dim"
down_revision = "dc292c986976"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Upgrade: Change vector dimension from 384 to 1536."""
    # Ensure pgvector extension exists (created in initial migration, but safe to re-run)
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # Add new column with correct dimension
    op.add_column(
        "document_chunks",
        sa.Column("embedding_new", Vector(1536), nullable=True),
    )

    # Copy existing embeddings - but they have wrong dimension!
    # We can't pad/truncate 384->1536 meaningfully.
    # Set to NULL to force re-embedding, preserving original text for regeneration.
    op.execute(
        "UPDATE document_chunks SET embedding_new = NULL WHERE embedding IS NOT NULL"
    )

    # Drop the old index on embedding
    op.execute("DROP INDEX IF EXISTS document_chunks_embedding_idx")

    # Drop the old column
    op.drop_column("document_chunks", "embedding")

    # Rename new column to embedding
    op.alter_column("document_chunks", "embedding_new", new_column_name="embedding")

    # Make embedding non-nullable again
    op.alter_column("document_chunks", "embedding", nullable=False)

    # Recreate the HNSW index on the new embedding column
    op.execute(
        "CREATE INDEX IF NOT EXISTS document_chunks_embedding_idx "
        "ON document_chunks USING hnsw (embedding vector_cosine_ops);"
    )


def downgrade() -> None:
    """Downgrade: Revert vector dimension from 1536 back to 384."""
    # Add old column back
    op.add_column(
        "document_chunks",
        sa.Column("embedding_old", Vector(384), nullable=True),
    )

    # Drop the index
    op.execute("DROP INDEX IF EXISTS document_chunks_embedding_idx")

    # Drop the 1536-dim column
    op.drop_column("document_chunks", "embedding")

    # Rename old column back
    op.alter_column("document_chunks", "embedding_old", new_column_name="embedding")

    # Make embedding non-nullable
    op.alter_column("document_chunks", "embedding", nullable=False)

    # Recreate the index
    op.execute(
        "CREATE INDEX IF NOT EXISTS document_chunks_embedding_idx "
        "ON document_chunks USING hnsw (embedding vector_cosine_ops);"
    )