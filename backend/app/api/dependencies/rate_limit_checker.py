"""
FastAPI dependencies for rate limiting.

Provides decorator-style and dependency-injection-based rate limit enforcement.
Integrates with authentication model for per-user and per-tenant limits.
"""


import structlog
from fastapi import Depends, Request

from app.api.dependencies.auth import get_current_user
from app.core.rate_limit_exception import RateLimitExceededError
from app.core.rate_limiter import RateLimitExceeded, get_rate_limiter
from app.models.user import UserResponse

logger = structlog.get_logger(__name__)


async def check_chat_message_limit(
    request: Request,
    current_user: UserResponse | None = Depends(get_current_user),
) -> None:
    """
    Dependency to enforce chat message rate limits.

    Checks both per-user and per-tenant limits. Unauthenticated requests
    use per-IP limits as fallback.

    Raises:
        RateLimitExceededError: If limit is exceeded
    """
    rate_limiter = await get_rate_limiter()
    config = rate_limiter.config
    policy = config.policies.get("chat_message")

    if not policy or not policy.is_enabled():
        return  # Rate limiting disabled

    # Extract client IP respecting proxy trust
    client_ip = rate_limiter._extract_client_ip(
        request.client.host if request.client else None,
        dict(request.headers),
    )

    # Check per-user limit
    if current_user and policy.per_user_per_minute > 0:
        key = f"rate_limit:chat_message:user:{current_user.id}"
        try:
            await rate_limiter.check_limit(key, policy.per_user_per_minute, 60)
        except RateLimitExceeded as e:
            logger.warning(
                "rate_limit_exceeded",
                limit_type="user",
                user_id=str(current_user.id),
                endpoint="chat_message",
            )
            raise RateLimitExceededError(
                limit_type="user",
                remaining=e.remaining,
                reset_at=e.reset_at,
                limit_window_seconds=e.limit_window_seconds,
            ) from e

    # Check per-tenant limit
    if current_user and policy.per_tenant_per_minute > 0:
        key = f"rate_limit:chat_message:tenant:{current_user.tenant_id}"
        try:
            await rate_limiter.check_limit(key, policy.per_tenant_per_minute, 60)
        except RateLimitExceeded as e:
            logger.warning(
                "rate_limit_exceeded",
                limit_type="tenant",
                tenant_id=str(current_user.tenant_id),
                endpoint="chat_message",
            )
            raise RateLimitExceededError(
                limit_type="tenant",
                remaining=e.remaining,
                reset_at=e.reset_at,
                limit_window_seconds=e.limit_window_seconds,
            ) from e

    # Check per-IP limit (fallback for unauthenticated)
    if policy.per_ip_per_hour > 0:
        key = f"rate_limit:chat_message:ip:{client_ip}"
        try:
            await rate_limiter.check_limit(key, policy.per_ip_per_hour, 3600)
        except RateLimitExceeded as e:
            logger.warning(
                "rate_limit_exceeded",
                limit_type="ip",
                client_ip=client_ip,
                endpoint="chat_message",
            )
            raise RateLimitExceededError(
                limit_type="ip",
                remaining=e.remaining,
                reset_at=e.reset_at,
                limit_window_seconds=e.limit_window_seconds,
            ) from e


async def check_search_limit(
    request: Request,
    current_user: UserResponse | None = Depends(get_current_user),
) -> None:
    """
    Dependency to enforce search rate limits.

    Similar to chat limits but for retrieval/search operations.
    """
    rate_limiter = await get_rate_limiter()
    config = rate_limiter.config
    policy = config.policies.get("search")

    if not policy or not policy.is_enabled():
        return

    client_ip = rate_limiter._extract_client_ip(
        request.client.host if request.client else None,
        dict(request.headers),
    )

    # Check per-user limit
    if current_user and policy.per_user_per_minute > 0:
        key = f"rate_limit:search:user:{current_user.id}"
        try:
            await rate_limiter.check_limit(key, policy.per_user_per_minute, 60)
        except RateLimitExceeded as e:
            logger.warning(
                "rate_limit_exceeded",
                limit_type="user",
                user_id=str(current_user.id),
                endpoint="search",
            )
            raise RateLimitExceededError(
                limit_type="user",
                remaining=e.remaining,
                reset_at=e.reset_at,
                limit_window_seconds=e.limit_window_seconds,
            ) from e

    # Check per-tenant limit
    if current_user and policy.per_tenant_per_minute > 0:
        key = f"rate_limit:search:tenant:{current_user.tenant_id}"
        try:
            await rate_limiter.check_limit(key, policy.per_tenant_per_minute, 60)
        except RateLimitExceeded as e:
            logger.warning(
                "rate_limit_exceeded",
                limit_type="tenant",
                tenant_id=str(current_user.tenant_id),
                endpoint="search",
            )
            raise RateLimitExceededError(
                limit_type="tenant",
                remaining=e.remaining,
                reset_at=e.reset_at,
                limit_window_seconds=e.limit_window_seconds,
            ) from e

    # Check per-IP limit
    if policy.per_ip_per_hour > 0:
        key = f"rate_limit:search:ip:{client_ip}"
        try:
            await rate_limiter.check_limit(key, policy.per_ip_per_hour, 3600)
        except RateLimitExceeded as e:
            logger.warning(
                "rate_limit_exceeded",
                limit_type="ip",
                client_ip=client_ip,
                endpoint="search",
            )
            raise RateLimitExceededError(
                limit_type="ip",
                remaining=e.remaining,
                reset_at=e.reset_at,
                limit_window_seconds=e.limit_window_seconds,
            ) from e


async def check_document_upload_limit(
    request: Request,
    current_user: UserResponse | None = Depends(get_current_user),
) -> None:
    """
    Dependency to enforce document upload rate limits.

    Prevents resource exhaustion from bulk uploads.
    """
    rate_limiter = await get_rate_limiter()
    config = rate_limiter.config
    policy = config.policies.get("document_upload")

    if not policy or not policy.is_enabled():
        return

    client_ip = rate_limiter._extract_client_ip(
        request.client.host if request.client else None,
        dict(request.headers),
    )

    # Check per-user limit
    if current_user and policy.per_user_per_minute > 0:
        key = f"rate_limit:upload:user:{current_user.id}"
        try:
            await rate_limiter.check_limit(key, policy.per_user_per_minute, 60)
        except RateLimitExceeded as e:
            logger.warning(
                "rate_limit_exceeded",
                limit_type="user",
                user_id=str(current_user.id),
                endpoint="upload",
            )
            raise RateLimitExceededError(
                limit_type="user",
                remaining=e.remaining,
                reset_at=e.reset_at,
                limit_window_seconds=e.limit_window_seconds,
            ) from e

    # Check per-tenant limit
    if current_user and policy.per_tenant_per_minute > 0:
        key = f"rate_limit:upload:tenant:{current_user.tenant_id}"
        try:
            await rate_limiter.check_limit(key, policy.per_tenant_per_minute, 60)
        except RateLimitExceeded as e:
            logger.warning(
                "rate_limit_exceeded",
                limit_type="tenant",
                tenant_id=str(current_user.tenant_id),
                endpoint="upload",
            )
            raise RateLimitExceededError(
                limit_type="tenant",
                remaining=e.remaining,
                reset_at=e.reset_at,
                limit_window_seconds=e.limit_window_seconds,
            ) from e

    # Check per-IP limit
    if policy.per_ip_per_hour > 0:
        key = f"rate_limit:upload:ip:{client_ip}"
        try:
            await rate_limiter.check_limit(key, policy.per_ip_per_hour, 3600)
        except RateLimitExceeded as e:
            logger.warning(
                "rate_limit_exceeded",
                limit_type="ip",
                client_ip=client_ip,
                endpoint="upload",
            )
            raise RateLimitExceededError(
                limit_type="ip",
                remaining=e.remaining,
                reset_at=e.reset_at,
                limit_window_seconds=e.limit_window_seconds,
            ) from e


async def check_auth_limit(
    request: Request,
) -> None:
    """
    Dependency to enforce authentication rate limits.

    IP-based only to prevent brute force attacks.
    """
    rate_limiter = await get_rate_limiter()
    config = rate_limiter.config
    policy = config.policies.get("auth_login")

    if not policy or not policy.is_enabled() or policy.per_ip_per_hour == 0:
        return

    client_ip = rate_limiter._extract_client_ip(
        request.client.host if request.client else None,
        dict(request.headers),
    )

    key = f"rate_limit:auth:ip:{client_ip}"
    try:
        await rate_limiter.check_limit(key, policy.per_ip_per_hour, 3600)
    except RateLimitExceeded as e:
        logger.warning(
            "rate_limit_exceeded",
            limit_type="ip",
            client_ip=client_ip,
            endpoint="auth",
        )
        raise RateLimitExceededError(
            limit_type="ip",
            remaining=e.remaining,
            reset_at=e.reset_at,
            limit_window_seconds=e.limit_window_seconds,
        ) from e
async def check_auth_refresh_limit(
    request: Request,
) -> None:
    """
    Dependency to enforce authentication refresh rate limits.

    IP-based only to prevent brute force attacks on refresh tokens.
    """
    rate_limiter = await get_rate_limiter()
    config = rate_limiter.config
    policy = config.policies.get("auth_refresh")

    if not policy or not policy.is_enabled() or policy.per_ip_per_hour == 0:
        return

    client_ip = rate_limiter._extract_client_ip(
        request.client.host if request.client else None,
        dict(request.headers),
    )

    key = f"rate_limit:auth_refresh:ip:{client_ip}"
    try:
        await rate_limiter.check_limit(key, policy.per_ip_per_hour, 3600)
    except RateLimitExceeded as e:
        logger.warning(
            "rate_limit_exceeded",
            limit_type="ip",
            client_ip=client_ip,
            endpoint="auth_refresh",
        )
        raise RateLimitExceededError(
            limit_type="ip",
            remaining=e.remaining,
            reset_at=e.reset_at,
            limit_window_seconds=e.limit_window_seconds,
        ) from e
