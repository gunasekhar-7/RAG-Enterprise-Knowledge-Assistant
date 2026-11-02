import os
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import logger, request_id_ctx_var, setup_logging

# ---------------------------------------------------------------------------
# OpenTelemetry Setup
# ---------------------------------------------------------------------------

OTEL_ENABLED = os.getenv("OTEL_ENABLED", "false").lower() == "true"
OTEL_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")

if OTEL_ENABLED:
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        trace_provider = TracerProvider(
            resource={
                "service.name": "rag-enterprise-knowledge-assistant",
                "service.namespace": "rag-assistant",
                "deployment.environment": os.getenv("ENVIRONMENT", "development"),
            },
        )
        trace.set_tracer_provider(trace_provider)

        if OTEL_ENDPOINT:
            try:
                from opentelemetry.exporter.otlp.proto.grpc import OTLPExporter
                otlp_exporter = OTLPExporter(endpoint=OTEL_ENDPOINT)
                trace_provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
                logger.info("OpenTelemetry OTLP exporter configured", endpoint=OTEL_ENDPOINT)
            except ImportError:
                logger.warning("OTLP exporter not available")

        try:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
            # Don't instrument here - will be done after app creation
        except Exception:
            pass
        try:
            from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
            AsyncPGInstrumentor.instrument()
        except Exception:
            pass
        try:
            from opentelemetry.instrumentation.celery import CeleryInstrumentor
            CeleryInstrumentor.instrument()
        except Exception:
            pass
        try:
            from opentelemetry.instrumentation.logging import LoggingInstrumentor
            LoggingInstrumentor().instrument()
        except Exception:
            pass

        logger.info("OpenTelemetry tracing and metrics enabled")
    except ImportError as e:
        logger.warning("opentelemetry_sdk_not_installed", error=str(e))
else:
    logger.info("OpenTelemetry disabled (OTEL_ENABLED=false)")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    # Startup
    setup_logging()
    from app.rag.retrieval.reranker import FlashRankReranker

    logger.info("Loading FlashRankReranker...")
    reranker = FlashRankReranker()
    await reranker.initialize()
    _app.state.reranker = reranker
    logger.info(
        "application_starting",
        app_name=settings.APP_NAME,
        environment=settings.ENVIRONMENT,
    )
    yield
    # Shutdown
    logger.info("application_shutdown", app_name=settings.APP_NAME)


def create_application() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description="Production-grade RAG Enterprise Knowledge Assistant API.",
        lifespan=lifespan,
        docs_url=None if settings.ENVIRONMENT != "development" else "/docs",
        redoc_url=None if settings.ENVIRONMENT != "development" else "/redoc",
        openapi_url=None if settings.ENVIRONMENT != "development" else "/openapi.json",
    )

    # Register exception handlers
    register_exception_handlers(app)

    # CORS Middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Request ID Middleware
    @app.middleware("http")
    async def add_request_id(request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:8]
        request.state.request_id = request_id
        request_id_ctx_var.set(request_id)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    # Root & Health Check Endpoints
    @app.get("/", tags=["Root"])
    async def root() -> dict[str, str]:
        docs_url = "/docs" if settings.ENVIRONMENT == "development" else None
        return {
            "message": f"Welcome to {settings.APP_NAME}",
            "status": "online",
            "docs_url": docs_url,
        }

    @app.get("/health/live", tags=["Health"])
    async def health_live() -> dict[str, str]:
        """Liveness check - indicates whether the process is running."""
        return {
            "status": "alive",
            "environment": settings.ENVIRONMENT,
            "version": "0.1.0",
        }

    @app.get("/health/ready", tags=["Health"])
    async def health_ready() -> JSONResponse:
        """Readiness check - indicates whether the app can serve requests.

        Checks critical dependencies: PostgreSQL connectivity, Redis connectivity.
        Returns 200 if ready, 503 if not ready.
        """
        ready = True
        checks = []

        # Check PostgreSQL
        try:
            from sqlalchemy import text

            from app.db.session import engine
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            checks.append({"dependency": "postgresql", "status": "pass"})
        except Exception as e:
            ready = False
            checks.append({"dependency": "postgresql", "status": "fail", "error": str(e)})

        # Check Redis
        try:
            import redis.asyncio as redis_async
            r = redis_async.from_url(settings.REDIS_URL)
            await r.ping()
            await r.close()
            checks.append({"dependency": "redis", "status": "pass"})
        except Exception as e:
            ready = False
            checks.append({"dependency": "redis", "status": "fail", "error": str(e)})

        # Check application state (reranker initialized)
        try:
            if hasattr(app.state, 'reranker') and app.state.reranker is not None:
                checks.append({"dependency": "reranker", "status": "pass"})
            else:
                ready = False
                checks.append({"dependency": "reranker", "status": "fail", "error": "not initialized"})
        except Exception as e:
            ready = False
            checks.append({"dependency": "reranker", "status": "fail", "error": str(e)})

        status_code = 200 if ready else 503
        content = {"status": "ready" if ready else "not_ready", "checks": checks}
        return JSONResponse(status_code=status_code, content=content)

    from app.api.v1.api import api_router

    app.include_router(api_router, prefix="/api/v1")

    return app


app = create_application()

# Apply OpenTelemetry instrumentation to the created app
if OTEL_ENABLED:
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        FastAPIInstrumentor.instrument_app(app)
    except Exception:
        pass

@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
