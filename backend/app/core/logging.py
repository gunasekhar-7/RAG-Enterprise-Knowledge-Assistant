import contextvars
import logging
import sys

import structlog

from app.core.config import settings
from app.core.pii_scrubber import scrub_pii

# Context variable for request ID
request_id_ctx_var: contextvars.ContextVar = contextvars.ContextVar("request_id", default="unknown")

# Context variable for tenant ID
tenant_id_ctx_var: contextvars.ContextVar = contextvars.ContextVar("tenant_id", default="unknown")

# Context variable for user ID
user_id_ctx_var: contextvars.ContextVar = contextvars.ContextVar("user_id", default="unknown")


def setup_logging() -> None:
    log_level = getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)

    shared_processors = [
        scrub_pii,
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    if settings.ENVIRONMENT == "production":
        # Structured JSON for production log collectors (CloudWatch, Datadog)
        processors = shared_processors + [
            structlog.processors.dict_tracebacks,
            structlog.processors.JSONRenderer(),
        ]
    else:
        # Colorful human-readable output for local dev
        processors = shared_processors + [
            structlog.dev.ConsoleRenderer(colors=True),
        ]

    structlog.configure(
        processors=processors,  # type: ignore
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=log_level,
    )


logger = structlog.get_logger()
