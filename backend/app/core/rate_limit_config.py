"""
Rate limiting configuration and validation.

Provides typed configuration classes and validators for rate limit policies.
Supports per-user, per-tenant, and per-IP limits with configurable backends.
"""

from dataclasses import dataclass
from ipaddress import AddressValueError, IPv4Network
from typing import Literal

import structlog

logger = structlog.get_logger(__name__)


class RateLimitConfigError(ValueError):
    """Raised when rate limit configuration is invalid."""

    pass


@dataclass
class RateLimitPolicy:
    """Configuration for a single rate-limit policy."""

    name: str
    per_user_per_minute: int = 0  # 0 = disabled
    per_tenant_per_minute: int = 0  # 0 = disabled
    per_ip_per_hour: int = 0  # 0 = disabled

    def __post_init__(self) -> None:
        """Validate the policy configuration."""
        if self.per_user_per_minute < 0:
            raise RateLimitConfigError(f"per_user_per_minute must be >= 0, got {self.per_user_per_minute}")
        if self.per_tenant_per_minute < 0:
            raise RateLimitConfigError(
                f"per_tenant_per_minute must be >= 0, got {self.per_tenant_per_minute}"
            )
        if self.per_ip_per_hour < 0:
            raise RateLimitConfigError(f"per_ip_per_hour must be >= 0, got {self.per_ip_per_hour}")

    def is_enabled(self) -> bool:
        """Check if any limit is enabled."""
        return self.per_user_per_minute > 0 or self.per_tenant_per_minute > 0 or self.per_ip_per_hour > 0


@dataclass
class RateLimitConfig:
    """Global rate limiting configuration."""

    # Backend configuration
    backend: Literal["redis", "memory"] = "redis"
    backend_url: str = "redis://localhost:6379/0"
    fail_mode: Literal["closed", "open"] = "closed"  # closed=block, open=allow on backend failure

    # Token bucket settings
    refill_interval_seconds: int = 60
    burst_multiplier: float = 1.5  # Allow 1.5x normal rate for burst window

    # Proxy trust settings
    trusted_proxies: list[IPv4Network] = None  # type: ignore
    proxy_headers: list[str] = None  # type: ignore

    # Endpoint policies
    policies: dict[str, RateLimitPolicy] = None  # type: ignore

    def __post_init__(self) -> None:
        """Initialize defaults and validate configuration."""
        if self.trusted_proxies is None:
            self.trusted_proxies = []
        if self.proxy_headers is None:
            self.proxy_headers = ["X-Forwarded-For", "X-Real-IP"]
        if self.policies is None:
            self.policies = {}

        # Validate backend configuration
        if self.backend not in ("redis", "memory"):
            raise RateLimitConfigError(f"Invalid backend: {self.backend}. Must be 'redis' or 'memory'")

        if self.fail_mode not in ("closed", "open"):
            raise RateLimitConfigError(f"Invalid fail_mode: {self.fail_mode}. Must be 'closed' or 'open'")

        if self.refill_interval_seconds <= 0:
            raise RateLimitConfigError(f"refill_interval_seconds must be > 0, got {self.refill_interval_seconds}")

        if self.burst_multiplier <= 1.0:
            raise RateLimitConfigError(f"burst_multiplier must be > 1.0, got {self.burst_multiplier}")

        logger.info(
            "rate_limit_config_initialized",
            backend=self.backend,
            fail_mode=self.fail_mode,
            policies=len(self.policies),
        )

    @classmethod
    def from_env(cls, settings) -> "RateLimitConfig":  # type: ignore
        """Build configuration from environment settings."""
        # Parse trusted proxies CIDR blocks
        trusted_proxies: list[IPv4Network] = []
        if hasattr(settings, "RATE_LIMIT_TRUSTED_PROXIES") and settings.RATE_LIMIT_TRUSTED_PROXIES:
            for cidr_str in settings.RATE_LIMIT_TRUSTED_PROXIES.split(","):
                try:
                    trusted_proxies.append(IPv4Network(cidr_str.strip()))
                except AddressValueError as e:
                    raise RateLimitConfigError(f"Invalid CIDR block: {cidr_str}") from e

        # Parse proxy headers
        proxy_headers: list[str] = []
        if hasattr(settings, "RATE_LIMIT_PROXY_HEADERS") and settings.RATE_LIMIT_PROXY_HEADERS:
            proxy_headers = [h.strip() for h in settings.RATE_LIMIT_PROXY_HEADERS.split(",")]

        # Build policies from environment
        policies = {
            "chat_message": RateLimitPolicy(
                name="chat_message",
                per_user_per_minute=getattr(settings, "RATE_LIMIT_CHAT_MESSAGE_USER", 10),
                per_tenant_per_minute=getattr(settings, "RATE_LIMIT_CHAT_MESSAGE_TENANT", 100),
                per_ip_per_hour=getattr(settings, "RATE_LIMIT_CHAT_MESSAGE_IP", 50),
            ),
            "search": RateLimitPolicy(
                name="search",
                per_user_per_minute=getattr(settings, "RATE_LIMIT_SEARCH_USER", 20),
                per_tenant_per_minute=getattr(settings, "RATE_LIMIT_SEARCH_TENANT", 300),
                per_ip_per_hour=getattr(settings, "RATE_LIMIT_SEARCH_IP", 100),
            ),
            "document_upload": RateLimitPolicy(
                name="document_upload",
                per_user_per_minute=getattr(settings, "RATE_LIMIT_UPLOAD_USER", 5),
                per_tenant_per_minute=getattr(settings, "RATE_LIMIT_UPLOAD_TENANT", 50),
                per_ip_per_hour=getattr(settings, "RATE_LIMIT_UPLOAD_IP", 20),
            ),
            "auth_login": RateLimitPolicy(
                name="auth_login",
                per_ip_per_hour=getattr(settings, "RATE_LIMIT_AUTH_IP", 10),
            ),
            "auth_refresh": RateLimitPolicy(
                name="auth_refresh",
                per_ip_per_hour=getattr(settings, "RATE_LIMIT_AUTH_REFRESH_IP", 10),
            ),
        }

        return cls(
            backend=getattr(settings, "RATE_LIMIT_BACKEND", "redis"),
            backend_url=getattr(settings, "RATE_LIMIT_BACKEND_URL", settings.REDIS_URL),
            fail_mode=getattr(settings, "RATE_LIMIT_FAIL_MODE", "closed"),
            refill_interval_seconds=getattr(settings, "RATE_LIMIT_REFILL_INTERVAL", 60),
            burst_multiplier=getattr(settings, "RATE_LIMIT_BURST_MULTIPLIER", 1.5),
            trusted_proxies=trusted_proxies,
            proxy_headers=proxy_headers,
            policies=policies,
        )
