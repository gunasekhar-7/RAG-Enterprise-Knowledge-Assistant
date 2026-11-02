"""Rate limit exceeded exception for API responses."""

from datetime import datetime
from typing import Any

from fastapi import status

from app.core.exceptions import AppError, ErrorCode


class RateLimitExceededError(AppError):
    """Raised when API rate limit is exceeded."""

    def __init__(
        self,
        limit_type: str = "user",  # "user", "tenant", "ip"
        remaining: int = 0,
        reset_at: datetime | None = None,
        limit_window_seconds: int = 60,
        details: dict[str, Any] | None = None,
    ) -> None:
        if reset_at is None:
            reset_at = datetime.utcnow()

        # Calculate retry-after seconds
        retry_after = max(0, int((reset_at - datetime.utcnow()).total_seconds()))

        super().__init__(
            message="Too many requests. Please try again later.",
            error_code=ErrorCode.RATE_LIMIT_EXCEEDED,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            details={
                **(details or {}),
                "limit_type": limit_type,
                "remaining": remaining,
                "reset_at": reset_at.isoformat(),
                "limit_window_seconds": limit_window_seconds,
                "retry_after_seconds": retry_after,
            },
            log_level="warning",
        )
        self.limit_type = limit_type
        self.remaining = remaining
        self.reset_at = reset_at
        self.limit_window_seconds = limit_window_seconds
        self.retry_after = retry_after
