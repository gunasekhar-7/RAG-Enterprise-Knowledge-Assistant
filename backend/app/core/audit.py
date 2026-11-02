from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.db import AuditLogModel


async def log_audit_event(
    db: AsyncSession,
    action_type: str,
    user_id: UUID | None = None,
    tenant_id: UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """
    Log an audit event to the audit_log table.
    """
    audit_log = AuditLogModel(
        action_type=action_type,
        user_id=user_id,
        tenant_id=tenant_id,
        details=details or {},
    )
    db.add(audit_log)
    # We don't commit here; the caller should commit the transaction.
    # This allows the audit log to be part of the same transaction as the action being audited.
