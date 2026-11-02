from prometheus_client import Counter, Gauge, Histogram

# --- Retrieval latency histogram ---
# Labels: architecture (e.g., "hybrid", "dense", "sparse")
RETRIEVAL_LATENCY = Histogram(
    'rag_retrieval_latency_seconds',
    'Latency of retrieval operations',
    ['architecture']
)

# --- Reranking latency histogram ---
RERANKING_LATENCY = Histogram(
    'rag_reranking_latency_seconds',
    'Latency of reranking operations',
    ['architecture']
)

# --- LLM latency histogram ---
# Labels: model_name, operation (e.g., "generate", "embed")
LLM_LATENCY = Histogram(
    'rag_llm_latency_seconds',
    'Latency of LLM operations',
    ['model_name', 'operation']
)

# --- Token usage counters ---
# Total tokens consumed (input + output) per model
TOKEN_USAGE_TOTAL = Counter(
    'rag_token_usage_total',
    'Total number of tokens used by LLM operations',
    ['model_name', 'token_type']  # token_type: "input", "output"
)

# --- Per-tenant usage tracking ---
# Document operations per tenant (upload, process, embed, vector_store)
TENANT_DOC_OPERATIONS = Counter(
    'rag_tenant_doc_operations_total',
    'Total number of document operations per tenant',
    ['tenant_id', 'operation']  # operation: "upload", "process", "embed", "vector_store"
)

# Estimimated cost per tenant (in milli-dollars or internal units)
# These are estimates based on token counts and operation counts
TENANT_ESTIMATED_COST_MILLIDOLS = Counter(
    'rag_tenant_estimated_cost_millidols_total',
    'Estimated cost in millidollers per tenant for LLM operations',
    ['tenant_id']
)

# --- Request/error counters ---
# API request counter by endpoint and status
API_REQUEST_COUNT = Counter(
    'rag_api_requests_total',
    'Total number of API requests',
    ['endpoint', 'method', 'status_code']
)

# LLM error counter by model and error type
LLM_ERROR_COUNT = Counter(
    'rag_llm_errors_total',
    'Total number of LLM errors',
    ['model_name', 'error_type']
)

# --- Ingestion metrics ---
# Document processing duration histogram
INGESTION_DURATION = Histogram(
    'rag_ingestion_duration_seconds',
    'Duration of document ingestion operations',
    ['stage']  # stage: "upload", "processing", "embedding", "vector_store"
)

# Document processing failure counter
INGESTION_FAILURES = Counter(
    'rag_ingestion_failures_total',
    'Total number of document ingestion failures',
    ['failure_type']  # failure_type: "parse", "embed", "vector_store", "chunking"
)

# --- Worker queue depth ---
# Celery task queue depth gauge
CELERY_QUEUE_DEPTH = Gauge(
    'rag_celery_queue_depth',
    'Current number of tasks in Celery queue',
    ['queue_name']
)

# --- Cache hit rate ---
# Cache hit/miss counters
CACHE_HITS = Counter(
    'rag_cache_hits_total',
    'Total number of cache hits',
    ['cache_type']  # cache_type: "embedding", "vector", "llm"
)

CACHE_MISSES = Counter(
    'rag_cache_misses_total',
    'Total number of cache misses',
    ['cache_type']
)
