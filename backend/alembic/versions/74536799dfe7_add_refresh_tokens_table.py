"""add_refresh_tokens_table

Revision ID: 74536799dfe7
Revises: 20261011_change_vector_dim
Create Date: 2026-10-12

This migration ensures the refresh_tokens table exists with all required indexes.
The table is now created in the initial migration (dc292c986976), so this migration
is a no-op that verifies the table structure.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy import inspect


# revision identifiers, used by Alembic.
revision: str = '74536799dfe7'
down_revision: Union[str, Sequence[str], None] = '20261011_change_vector_dim'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Verify refresh_tokens table exists with required indexes."""
    # Get connection and inspector
    conn = op.get_bind()
    inspector = inspect(conn)
    
    # Check if table exists
    if not inspector.has_table("refresh_tokens"):
        # Table doesn't exist (shouldn't happen in fresh install since initial migration creates it)
        # But create it just in case for upgrade paths
        op.create_table(
            "refresh_tokens",
            sa.Column("id", PG_UUID(as_uuid=True), primary_key=True),
            sa.Column(
                "user_id",
                PG_UUID(as_uuid=True),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
                index=True,
            ),
            sa.Column("jti", sa.String(), unique=True, nullable=False, index=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("family_id", sa.String(), nullable=True, index=True),
            sa.Column("token_hash", sa.String(), nullable=False),
            sa.UniqueConstraint("user_id", "jti", name="uq_refresh_token_user_jti"),
        )

    # Ensure indexes exist (idempotent)
    indexes = {idx["name"] for idx in inspector.get_indexes("refresh_tokens")}
    if "ix_refresh_tokens_expires_at" not in indexes:
        op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"])
    if "ix_refresh_tokens_revoked_at" not in indexes:
        op.create_index("ix_refresh_tokens_revoked_at", "refresh_tokens", ["revoked_at"])


def downgrade() -> None:
    """Downgrade: Drop refresh_tokens table."""
    # Note: We don't actually drop the table on downgrade because it's created
    # in the initial migration. This downgrade is a no-op to preserve data integrity.
    pass