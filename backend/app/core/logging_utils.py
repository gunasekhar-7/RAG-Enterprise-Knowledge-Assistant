"""Utility functions for structured logging context binding."""

import uuid

from fastapi import Request

from app.core.logging import request_id_ctx_var, tenant_id_ctx_var, user_id_ctx_var


def bind_request_context(request: Request | None = None,
                         request_id: str | None = None,
                         tenant_id: str | None = None,
                         user_id: str | None = None) -> dict:
    """
    Bind request context to a dictionary for structlog event dict.
    
    This ensures consistent inclusion of correlation IDs across API and workers.
    
    Args:
        request: FastAPI Request object (to extract X-Request-ID header)
        request_id: Explicit request ID (overrides header-based ID)
        tenant_id: Tenant ID (overrides context var)
        user_id: User ID (overrides context var)
    
    Returns:
        Dictionary with request_id, tenant_id, user_id keys
    """
    # Use explicit request_id if provided, otherwise try to extract from header
    if request_id is None:
        if request is not None:
            request_id = request.headers.get("X-Request-ID")
        if request_id is None:
            request_id = str(uuid.uuid4())[:8]

    # Use provided values or fall back to context vars
    final_tenant_id = tenant_id or tenant_id_ctx_var.get()
    final_user_id = user_id or user_id_ctx_var.get()

    return {
        "request_id": request_id,
        "tenant_id": final_tenant_id,
        "user_id": final_user_id,
    }


def correlate_log(logger, method_name, event_dict):
    """
    Processor that ensures correlation IDs are always present in log events.
    
    This runs as a structlog processor and guarantees that request_id,
    tenant_id, and user_id are included in every log event.
    """
    # Add request_id from context var if not already in event dict
    if "request_id" not in event_dict:
        event_dict["request_id"] = request_id_ctx_var.get()

    # Add tenant_id from context var if not already in event dict
    if "tenant_id" not in event_dict:
        event_dict["tenant_id"] = tenant_id_ctx_var.get()

    # Add user_id from context var if not already in event dict
    if "user_id" not in event_dict:
        event_dict["user_id"] = user_id_ctx_var.get()

    return event_dict
