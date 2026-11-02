
import structlog

# OpenTelemetry imports with graceful fallback
try:
    from opentelemetry import trace as ot_trace
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.logging import LoggingInstrumentor
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
    from opentelemetry.util.types import AttributeValue
    OTEL_AVAILABLE = True
except ImportError:
    OTEL_AVAILABLE = False

logger = structlog.get_logger(__name__)

# Global tracer provider (lazy initialization)
_tracer_provider = None
_tracer = None


def init_tracing(
    environment: str = "development",
    service_name: str = "rag-knowledge-assistant",
    enable_console_export: bool = True,
    otlp_endpoint: str | None = None,
) -> None:
    """
    Initialize OpenTelemetry tracer provider.
    
    Args:
        environment: "development" or "production"
        service_name: Name for the service in traces
        enable_console_export: If True, exports spans to console (dev)
        otlp_endpoint: If set, exports spans to OTLP endpoint (prod)
    """
    global _tracer_provider, _tracer

    if OTEL_AVAILABLE:
        # Set up tracer provider
        _tracer_provider = TracerProvider()
        ot_trace.set_tracer_provider(_tracer_provider)

        # Configure exporter
        if environment == "production" and otlp_endpoint:
            # In production, use OTLP exporter
            from opentelemetry.exporter.otlp.proto.grpc import OTLPSpanExporter
            otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint)
            _tracer_provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
            logger.info("OpenTelemetry initialized with OTLP exporter", endpoint=otlp_endpoint)
        elif enable_console_export:
            # In development, use console exporter
            console_exporter = ConsoleSpanExporter()
            _tracer_provider.add_span_processor(BatchSpanProcessor(console_exporter))
            logger.info("OpenTelemetry initialized with console exporter")

        # Set up FastAPI instrumentation
        FastAPIInstrumentor().instrument()

        # Set up logging instrumentor (correlates structlog with traces)
        LoggingInstrumentor().instrument(
            set_logging_format=True,
        )

        _tracer = ot_trace.get_tracer(service_name)
        logger.info("OpenTelemetry fully initialized", service=service_name, environment=environment)
    else:
        # OpenTelemetry not installed - just log
        logger.info("OpenTelemetry not available - tracing disabled")
        _tracer = None


def get_tracer(name: str = None) -> "ot_trace.Tracer":
    """Get a tracer instance."""
    if _tracer:
        if name:
            return _tracer.get_tracer(name)
        return _tracer
    # Fallback: create a no-op tracer
    if OTEL_AVAILABLE:
        return ot_trace.get_tracer(__name__)
    return None


def trace_request_id_middleware(request, call_next):
    """
    Middleware that adds request ID to trace context.
    Should be used alongside the X-Request-ID middleware.
    """
    import uuid


    # This is a minimal implementation - full integration
    # would use the request_id from the existing middleware
    request_id = getattr(request.state, 'request_id', None)
    if not request_id:
        request_id = str(uuid.uuid4())[:8]

    # Set as structlog context variable
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)

    return request_id


def add_trace_attributes(
    span,
    operation: str,
    tenant_id: str = None,
    user_id: str = None,
    **kwargs,
) -> None:
    """Add common attributes to a span."""
    if span:
        span.set_attribute("http.route", operation)
        if tenant_id:
            span.set_attribute("tenant.id", tenant_id)
        if user_id:
            span.set_attribute("user.id", user_id)
        for key, value in kwargs.items():
            if value is not None:
                span.set_attribute(f"custom.{key}", str(value))
