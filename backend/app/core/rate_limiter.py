"""
Distributed rate limiter using Redis with token bucket algorithm.

Supports per-user, per-tenant, and per-IP rate limiting with atomic operations.
Includes graceful degradation on Redis failure based on configuration.
"""

import time
from datetime import datetime, timedelta
from ipaddress import IPv4Address

import redis.asyncio as redis_async
import structlog

from app.core.rate_limit_config import RateLimitConfig

logger = structlog.get_logger(__name__)


class RateLimitExceeded(Exception):
    """Raised when rate limit is exceeded."""

    def __init__(
        self,
        limit_type: str,  # "user", "tenant", "ip"
        remaining: int,
        reset_at: datetime,
        limit_window_seconds: int,
    ) -> None:
        self.limit_type = limit_type
        self.remaining = remaining
        self.reset_at = reset_at
        self.limit_window_seconds = limit_window_seconds
        super().__init__(f"Rate limit exceeded ({limit_type})")


class DistributedRateLimiter:
    """
    Redis-backed distributed rate limiter using token bucket algorithm.

    Ensures atomic operations across multiple instances via Lua scripts.
    Supports fallback to local limiting for development.
    """

    # Lua script for atomic token bucket increment and limit check
    # Returns: [tokens_remaining, reset_timestamp]
    LUA_SCRIPT = """
    local key = KEYS[1]
    local limit = tonumber(ARGV[1])
    local window_seconds = tonumber(ARGV[2])
    local now = tonumber(ARGV[3])

    -- Get current bucket state
    local exists = redis.call('EXISTS', key)
    local tokens = limit  -- Start with full bucket
    local last_refill = now

    if exists == 1 then
        local parts = redis.call('HMGET', key, 'tokens', 'last_refill')
        tokens = tonumber(parts[1]) or limit
        last_refill = tonumber(parts[2]) or now
    end

    -- Refill tokens based on time elapsed
    local time_passed = now - last_refill
    local refill_rate = limit / window_seconds  -- tokens per second
    local tokens_to_add = math.floor(time_passed * refill_rate)

    if tokens_to_add > 0 then
        tokens = math.min(limit, tokens + tokens_to_add)
        last_refill = now + (tokens_to_add / refill_rate)
    end

    -- Check if limit exceeded
    local reset_at = last_refill + window_seconds
    if tokens > 0 then
        tokens = tokens - 1
        redis.call('HSET', key, 'tokens', tokens, 'last_refill', last_refill)
        redis.call('EXPIRE', key, window_seconds + 10)
        return {tokens, reset_at}
    else
        return {-1, reset_at}  -- -1 indicates limit exceeded
    end
    """

    def __init__(self, config: RateLimitConfig) -> None:
        """
        Initialize the rate limiter.

        Args:
            config: RateLimitConfig instance with backend and policy settings
        """
        self.config = config
        self.redis_client: redis_async.Redis | None = None
        self.local_buckets: dict = {}  # Fallback for development
        self.script_sha: str | None = None

    async def initialize(self) -> None:
        """Initialize Redis connection and load Lua script."""
        if self.config.backend == "redis":
            try:
                self.redis_client = await redis_async.from_url(
                    self.config.backend_url, decode_responses=False
                )
                # Test connection
                await self.redis_client.ping()
                # Load Lua script
                self.script_sha = await self.redis_client.script_load(self.LUA_SCRIPT)
                logger.info("redis_rate_limiter_initialized", backend_url=self.config.backend_url)
            except Exception as e:
                logger.error("redis_connection_failed", error=str(e))
                if self.config.fail_mode == "closed":
                    raise
                # Fall back to local limiting
                self.config.backend = "memory"

    async def close(self) -> None:
        """Close Redis connection."""
        if self.redis_client:
            await self.redis_client.close()

    def _extract_client_ip(self, client_host: str | None, headers: dict[str, str]) -> str:
        """
        Extract client IP, respecting trusted proxies.

        Args:
            client_host: Direct connection client host
            headers: Request headers

        Returns:
            Client IP address
        """
        # If no direct connection info, use headers
        if not client_host or client_host == "unknown":
            for header in self.config.proxy_headers:
                if header in headers:
                    # Take first IP from comma-separated list
                    ips = headers[header].split(",")
                    return ips[0].strip()
            return "unknown"

        # Check if direct connection is from trusted proxy
        try:
            client_ip = IPv4Address(client_host)
            for trusted_network in self.config.trusted_proxies:
                if client_ip in trusted_network:
                    # Connection is from trusted proxy, check forwarded headers
                    for header in self.config.proxy_headers:
                        if header in headers:
                            ips = headers[header].split(",")
                            return ips[0].strip()
        except ValueError:
            pass

        # Use direct connection IP
        return client_host

    async def check_limit(
        self,
        key: str,
        limit: int,
        window_seconds: int,
    ) -> tuple[bool, int, datetime]:
        """
        Check if a request is within rate limits.

        Args:
            key: Rate limit key (e.g., "rate_limit:user:{user_id}")
            limit: Maximum requests allowed in window
            window_seconds: Time window in seconds

        Returns:
            Tuple of (allowed: bool, remaining: int, reset_at: datetime)

        Raises:
            RateLimitExceeded: If limit is exceeded
        """
        if limit <= 0:
            # Limit disabled
            return True, float('inf'), datetime.utcnow() + timedelta(seconds=window_seconds)

        try:
            now = time.time()

            if self.config.backend == "redis" and self.redis_client and self.script_sha:
                # Use Redis with atomic Lua script
                result = await self.redis_client.evalsha(
                    self.script_sha,
                    1,
                    key,
                    limit,
                    window_seconds,
                    now,
                )
                remaining, reset_timestamp = result

                if remaining == -1:
                    # Limit exceeded
                    reset_at = datetime.utcfromtimestamp(reset_timestamp)
                    raise RateLimitExceeded(
                        limit_type="unknown",
                        remaining=0,
                        reset_at=reset_at,
                        limit_window_seconds=window_seconds,
                    )

                reset_at = datetime.utcfromtimestamp(reset_timestamp)
                return True, remaining, reset_at
            else:
                # Fallback to local memory (development only)
                return self._check_limit_local(key, limit, window_seconds, now)

        except RateLimitExceeded:
            raise
        except Exception as e:
            logger.error("rate_limit_check_error", error=str(e), key=key)

            if self.config.fail_mode == "closed":
                # Fail safe: block the request
                reset_at = datetime.utcnow() + timedelta(seconds=window_seconds)
                raise RateLimitExceeded(
                    limit_type="error",
                    remaining=0,
                    reset_at=reset_at,
                    limit_window_seconds=window_seconds,
                )
            else:
                # Fail open: allow the request
                return True, limit, datetime.utcnow() + timedelta(seconds=window_seconds)

    def _check_limit_local(
        self,
        key: str,
        limit: int,
        window_seconds: int,
        now: float,
    ) -> tuple[bool, int, datetime]:
        """
        Local (non-Redis) rate limit check using in-memory buckets.

        Args:
            key: Rate limit key
            limit: Maximum requests in window
            window_seconds: Time window in seconds
            now: Current timestamp

        Returns:
            Tuple of (allowed: bool, remaining: int, reset_at: datetime)

        Raises:
            RateLimitExceeded: If limit exceeded
        """
        if key not in self.local_buckets:
            self.local_buckets[key] = {"tokens": limit, "last_refill": now}

        bucket = self.local_buckets[key]
        time_passed = now - bucket["last_refill"]
        refill_rate = limit / window_seconds
        tokens_to_add = int(time_passed * refill_rate)

        if tokens_to_add > 0:
            bucket["tokens"] = min(limit, bucket["tokens"] + tokens_to_add)
            bucket["last_refill"] += tokens_to_add / refill_rate

        reset_at_timestamp = bucket["last_refill"] + window_seconds
        reset_at = datetime.utcfromtimestamp(reset_at_timestamp)

        if bucket["tokens"] > 0:
            bucket["tokens"] -= 1
            return True, bucket["tokens"], reset_at
        else:
            raise RateLimitExceeded(
                limit_type="local",
                remaining=0,
                reset_at=reset_at,
                limit_window_seconds=window_seconds,
            )

    async def reset(self, key: str) -> None:
        """Reset rate limit for a key."""
        if self.config.backend == "redis" and self.redis_client:
            await self.redis_client.delete(key)
        else:
            if key in self.local_buckets:
                del self.local_buckets[key]


# Global rate limiter instance
_rate_limiter: DistributedRateLimiter | None = None


async def get_rate_limiter(config: RateLimitConfig | None = None) -> DistributedRateLimiter:
    """Get or create the global rate limiter instance."""
    global _rate_limiter

    if _rate_limiter is None:
        if config is None:
            from app.core.config import settings
            config = RateLimitConfig.from_env(settings)

        _rate_limiter = DistributedRateLimiter(config)
        await _rate_limiter.initialize()

    return _rate_limiter


async def reset_rate_limiter() -> None:
    """Reset the global rate limiter instance (for testing)."""
    global _rate_limiter
    if _rate_limiter is not None:
        await _rate_limiter.close()
        _rate_limiter = None
