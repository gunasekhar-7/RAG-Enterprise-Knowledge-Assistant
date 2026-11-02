"""Initial migration

Revision ID: dc292c986976
Revises:
Create Date: 2026-10-03 01:08:38.318861

"""
from typing import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID

# revision identifiers, used by Alembic.
revision: str = "dc292c986976"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create all initial tables."""
    # Create pgvector extension for vector embeddings
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # Create users table
    op.create_table(
        "users",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(), unique=True, index=True, nullable=False),
        sa.Column("hashed_password", sa.String(), nullable=False),
        sa.Column("full_name", sa.String(), nullable=False),
        sa.Column("role", sa.String(), default="employee", nullable=False),
        sa.Column("tenant_id", PG_UUID(as_uuid=True), index=True, nullable=False),
        sa.Column("is_active", sa.Boolean(), default=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Create conversations table
    op.create_table(
        "conversations",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", PG_UUID(as_uuid=True), index=True, nullable=False),
        sa.Column("user_id", PG_UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Create messages table
    op.create_table(
        "messages",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column("conversation_id", PG_UUID(as_uuid=True), sa.ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Create documents table
    op.create_table(
        "documents",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", PG_UUID(as_uuid=True), index=True, nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("mime_type", sa.String(), nullable=False),
        sa.Column("sha256_hash", sa.String(), index=True, nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("token_count", sa.Integer(), default=0),
        sa.Column("storage_key", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    # Create refresh_tokens table
    op.create_table(
        "refresh_tokens",
        sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", PG_UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("jti", sa.String(), unique=True, nullable=False, index=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("family_id", sa.String(), nullable=True, index=True),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.UniqueConstraint("user_id", "jti", name="uq_refresh_token_user_jti"),
    )
    op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"])
    op.create_index("ix_refresh_tokens_revoked_at", "refresh_tokens", ["revoked_at"])

    # Create document_chunks table
    op.create_table(
        "document_chunks",
        sa.Column("chunk_id", sa.String(), primary_key=True),
        sa.Column("document_id", PG_UUID(as_uuid=True), index=True, nullable=False),
        sa.Column("tenant_id", PG_UUID(as_uuid=True), index=True, nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("section_heading", sa.String(), nullable=True),
        sa.Column("custom_metadata", sa.JSON(), default=dict),
        sa.Column("embedding", sa.LargeBinary(), nullable=False),  # Placeholder, will be replaced by pgvector Vector in later migration
    )

    # Create indexes for document_chunks
    op.create_index("idx_chunks_tenant_doc", "document_chunks", ["tenant_id", "document_id"])


def downgrade() -> None:
    """Drop all tables."""
    op.drop_index("idx_chunks_tenant_doc", table_name="document_chunks")
    op.drop_table("document_chunks")
    op.drop_index("ix_refresh_tokens_revoked_at", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_expires_at", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_table("documents")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("users")