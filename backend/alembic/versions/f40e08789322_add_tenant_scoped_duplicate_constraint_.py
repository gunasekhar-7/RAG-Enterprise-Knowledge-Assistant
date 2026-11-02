"""add_tenant_scoped_duplicate_constraint_and_chunk_uniqueness

Revision ID: f40e08789322
Revises: 72d268e37a86
Create Date: 2026-10-13 13:11:23.099724

This migration adds:
1. Unique constraint on documents(tenant_id, sha256_hash) for tenant-scoped duplicate detection
2. Unique constraint on document_chunks(chunk_id) (already PK but ensuring it's explicit)
3. Unique constraint on document_chunks(document_id, chunk_id) for idempotent chunk insertion
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f40e08789322'
down_revision: Union[str, Sequence[str], None] = '72d268e37a86'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # 1. Add unique constraint on documents for tenant-scoped duplicate detection
    # Only applies to documents that are completed or processing (not failed)
    op.create_index(
        "uq_documents_tenant_sha256_active",
        "documents",
        ["tenant_id", "sha256_hash"],
        unique=True,
        postgresql_where=sa.text("status IN ('completed', 'processing')"),
    )

    # 2. Ensure document_chunks has explicit unique constraint on chunk_id (PK)
    # chunk_id is already primary key, but verify it's set up correctly
    # No action needed - chunk_id is already PRIMARY KEY

    # 3. Add unique constraint on document_chunks for (document_id, chunk_id)
    # This ensures idempotent chunk insertion during retries
    op.create_unique_constraint(
        "uq_document_chunks_document_chunk",
        "document_chunks",
        ["document_id", "chunk_id"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("uq_document_chunks_document_chunk", "document_chunks", type_="unique")
    op.drop_index("uq_documents_tenant_sha256_active", table_name="documents")
