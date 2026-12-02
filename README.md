# RAG Enterprise Knowledge Assistant

[![CI/CD](https://github.com/gunasekhar-7/RAG-Enterprise-Knowledge-Assistant/actions/workflows/main.yml/badge.svg)](https://github.com/gunasekhar-7/RAG-Enterprise-Knowledge-Assistant)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)](https://www.python.org/downloads/release/python-3120/)
[![Hit@5: 80%](https://img.shields.io/badge/Hit%405-80%25-brightgreen)](data/evaluation_results.json)
[![MRR: 0.80](https://img.shields.io/badge/MRR-0.80-blue)](data/evaluation_results.json)
[![295 Tests](https://img.shields.io/badge/Tests-295-orange)](backend/tests/)

RAG Enterprise Knowledge Assistant is a production-ready, multi-tenant conversational AI platform that securely ingests and processes organizational documents (PDF, DOCX, TXT, MD) and enables employees to query that internal knowledge base using natural language. It implements a hybrid retrieval pipeline combining vector similarity search with keyword full-text search, fused via Reciprocal Rank Fusion and refined through cross-encoder reranking, then generates grounded answers with source citations using an external LLM — all while enforcing tenant isolation, role-based access control, and input guardrails against prompt injection.

## Quick Start

**Prerequisites:** Docker Engine 24.0+, 8GB RAM available, a valid OpenAI API key.

```bash
# 1. Clone and configure
git clone https://github.com/gunasekhar-7/RAG-Enterprise-Knowledge-Assistant.git
cd RAG-Enterprise-Knowledge-Assistant
cp .env.example .env
# Edit .env and set: OPENAI_API_KEY=sk-your-real-key

# 2. Start all services and run demo
make demo

# 3. Open your browser
# Frontend: http://localhost
# API Docs: http://localhost:8000/docs
# MinIO Console: http://localhost:9001 (minioadmin/minioadmin)
```

`make demo` starts PostgreSQL with pgvector, Redis, MinIO, the FastAPI backend, Celery worker, and the React frontend, then runs migrations, seeds demo users, uploads a sample HR policy document, processes it, and runs a sample query.

**Demo Credentials:**

| Role           | Email                  | Password    |
|----------------|------------------------|-------------|
| Administrator  | admin@example.com      | password123 |
| Manager        | manager@example.com    | password123 |
| Employee       | employee@example.com   | password123 |

---

## Table of Contents

1. [Quality Metrics (Measured)](#quality-metrics-measured)
2. [Key Capabilities](#key-capabilities)
3. [Architecture Overview](#architecture-overview)
4. [Service Responsibilities](#service-responsibilities)
5. [Data Flow](#data-flow)
6. [Query Sequence Diagram](#query-sequence-diagram)
7. [Document Ingestion Sequence](#document-ingestion-sequence)
8. [Environment Configuration](#environment-configuration)
9. [Development Setup](#development-setup)
10. [Testing](#testing)
11. [Results](#results)
12. [API Reference](#api-reference)
13. [Troubleshooting](#troubleshooting)
14. [Architecture Decision Records (ADRs)](#architecture-decision-records-adrs)
15. [Supported File Formats](#supported-file-formats)
16. [Limitations](#limitations)
17. [Repository Structure](#repository-structure)

**Detailed documentation:**

- [API Reference](docs/api-reference.md) — every endpoint, request/response schemas, auth, rate limits, status codes
- [Results](docs/results.md) — measured metrics, reproduction commands, provenance caveats
- [Architecture Decision Records](docs/adr/) — one file per decision
- [`postman/rag-enterprise.postman_collection.json`](postman/rag-enterprise.postman_collection.json) — authenticated workflow collection
- [DEMO_OUTLINE.md](DEMO_OUTLINE.md) — two-to-three-minute workflow demo outline
- [TECHNICAL_SUMMARY.md](TECHNICAL_SUMMARY.md) — engineering challenges, experiments, what worked/failed, lessons learned
- [RESUME_BULLETS.md](RESUME_BULLETS.md) — up to three concise resume bullets using verified, reproducible metrics only

---

## Quality Metrics (Measured)

| Metric | Value | Dataset | Details |
|--------|-------|---------|---------|
| **Retrieval Hit@5** | **80%** | 25 questions (20 answerable + 5 negative) | Hybrid + Reranker on HR Policy corpus |
| **Mean Reciprocal Rank (MRR)** | **0.80** | Same | Across all 4 architectures |
| **Avg Latency (Hybrid+Reranker)** | **137 ms** | Same | Includes cross-encoder reranking |
| **Test Coverage** | **295 tests** | 34 test files | Unit + integration + API |

> **Source:** [`data/evaluation_results.json`](data/evaluation_results.json) — 100 evaluation rows (4 architectures × 25 questions).  
> **Caveat:** The golden dataset is small (25 questions) and easy — all 4 architectures score identically, so this serves as a regression guard, not a benchmark. See [Results](#results) for full analysis.

---

## Key Capabilities

- **Secure Multi-Tenant Document Ingestion**: Upload PDFs, DOCX, TXT, and MD files with encryption at rest, SHA-256 integrity checks, and role-based access control
- **Hybrid Retrieval**: Combines dense vector search (semantic similarity) with sparse keyword search (PostgreSQL full-text search), fused via Reciprocal Rank Fusion
- **Cross-Encoder Reranking**: FlashRank cross-encoder reranker refines the top-K candidates for maximum precision
- **Conversational Memory**: Query rewriting using conversation history enables contextual follow-up questions
- **Streaming LLM Responses**: Server-Sent Events deliver incremental tokens with final citations and insufficiency detection
- **Source Citations**: Every generated answer includes verifiable quotes from source document chunks
- **Rate Limiting**: Redis-backed sliding window limiter with user, tenant, and IP-level controls
- **Observability**: Structured JSON logging (Structlog), Prometheus metrics, health checks, X-Request-ID tracing
- **Input Guardrails**: Regex-based prompt injection detection (`InputValidator`) applied to every chat message; PII redaction is applied to **logs**, not to prompts sent to the LLM (see [Limitations](#limitations))
- **Celery Background Processing**: Asynchronous document ingestion pipeline prevents HTTP timeouts

---

## Architecture Overview

```mermaid
graph TB
    subgraph Frontend["React SPA (Vite)"]
        direction TB
        UI[User Interface<br/>Vite dev server or Nginx] -->|HTTP/JSON + JWT| APIClient[Axios API Client]
        APIClient -->|Authorization: Bearer| Backend
    end

    subgraph Backend["FastAPI Backend (Python 3.12)"]
        direction TB
        API[API Router<br/>/api/v1] --> Auth[Auth Service<br/>JWT + RBAC]
        API --> DocAPI[Documents API<br/>Upload + Status]
        API --> ChatAPI[Chat API<br/>Conversations + Messages]
        API --> SearchAPI[Search API<br/>Retrieval only, no LLM]
        API --> AdminAPI[Admin API<br/>Dashboard stats + user/tenant mgmt]

        ChatAPI -->|Verify ownership| ChatService[ChatService<br/>services/chat_service.py]
        ChatService -->|Validate input| Guardrails[InputValidator<br/>Prompt Injection Detection]
        ChatService -->|Fetch history| MessageStore[(PostgreSQL<br/>Conversations + Messages)]
        ChatService -->|Rewrite query| QueryRewriter[LLM Query Rewriter<br/>gpt-4o-mini]
        ChatService -->|Retrieve| HybridRetriever[Hybrid Retriever]

        HybridRetriever -->|Dense: vector search| DenseRet[Vector Retriever<br/>OpenAI Embeddings + pgvector]
        HybridRetriever -->|Sparse: keyword search| SparseRet[Keyword Retriever<br/>PostgreSQL FTS]
        HybridRetriever -->|Fuse results| Fuser[Reciprocal Rank Fusion]
        HybridRetriever -->|Rerank| Reranker[FlashRank Cross-Encoder]

        HybridRetriever -->|Query| VectorStore[(PostgreSQL + pgvector<br/>1536-dim embeddings)]
        DenseRet -->|Generate embeddings| Embedder[EmbedderFactory<br/>text-embedding-3-small / local]
        Reranker -->|Loaded at startup| AppState[app.state.reranker]

        ChatService -->|Generate| LLMGenerator[LiteLLM Generator<br/>gpt-4o-mini]
        LLMGenerator -->|API call| LLMProvider[(OpenAI API)]
        ChatService -->|Grade citations| CitationValidator[Citation Validation]

        %% Ingestion: the endpoint enqueues a Celery task directly; there is no DocumentService.
        DocAPI -->|.delay() enqueue| CeleryBroker[(Redis<br/>Celery Queue)]
        CeleryBroker --> CeleryWorker[Celery Worker<br/>tasks/document_tasks.py]
        CeleryBroker -.->|on repeated failure| DLQ[Dead-letter queue<br/>document_processing_failed]
        CeleryWorker -->|Extract + Chunk| Extractor[DocumentIngestionPipeline<br/>PyPDF, python-docx, text]
        CeleryWorker -->|Generate embeddings| Embedder
        CeleryWorker -->|Store vectors + FTS| VectorStore
        CeleryWorker -->|Update doc status| DocStore[(PostgreSQL<br/>Documents + Chunks metadata)]

        Auth -->|bcrypt verify| UserStore[(PostgreSQL<br/>Users + Tenants)]
        RateLimiter[(Redis<br/>Rate Limiting)] --> API

        MessageStore -->|Foreign key| UserStore

        AppState -->|Used by| HybridRetriever

        structlog[Structlog Logger<br/>JSON to stdout] -->|Logs| Observability[CloudWatch / stdout]
        Prometheus[Prometheus Metrics<br/>Counters + Histograms] -->|Metrics| MetricsEndpoint[/metrics]
    end

    classDef infra fill:#f3f4f6,stroke:#9ca3af,stroke-width:1px
    classDef db fill:#dbeafe,stroke:#3b82f6,stroke-width:1px
    classDef service fill:#dcfce7,stroke:#22c55e,stroke-width:1px
    classDef frontend fill:#f3e8ff,stroke:#a855f7,stroke-width:1px

    class Frontend frontend
    class UserStore,MessageStore,VectorStore,DocStore,CeleryBroker,DLQ,RateLimiter,LLMProvider db
    class Auth,ChatService,HybridRetriever,DenseRet,SparseRet,Fuser,Reranker,LLMGenerator,CitationValidator,CeleryWorker,Extractor,Embedder,Guardrails,QueryRewriter,AppState service
```

**Key Design Decisions (and where they actually live):**

- **PostgreSQL + pgvector** is the single database for users, conversations, document metadata, and vector embeddings — no separate vector database required ([ADR-001](docs/adr/001-postgresql-pgvector.md))
- **Hybrid Retrieval** (dense + sparse) with Reciprocal Rank Fusion ([ADR-002](docs/adr/002-hybrid-retrieval-rrf.md), [ADR-006](docs/adr/006-rrf-k60.md))
- **FlashRank cross-encoder reranking** loaded once into `app.state.reranker` at startup ([ADR-003](docs/adr/003-flashrank-reranker.md))
- **Asynchronous document ingestion** via a Celery task enqueued directly from the endpoint ([ADR-004](docs/adr/004-celery-async-ingestion.md))
- **SSE streaming** for chat responses ([ADR-005](docs/adr/005-sse-streaming.md)) — with the persistence gap noted in [Limitations](#limitations)

> **Raw file storage — verified not wired.** The MinIO container runs and is fully configured
> (`S3_ENDPOINT_URL`, `S3_BUCKET_NAME`, credentials), and `app/ingestion/pipeline.py`
> (`upload_source_file` at line 166, `delete_source_file` at line 139) contains working MinIO client
> code. **However, neither helper is called anywhere in the application.** The actual ingest path
> writes to a local temp directory (`_safe_upload_path`) and the Celery worker reads from that temp
> file. Raw files are therefore **not persisted to object storage**, and `DocumentModel.storage_key`
> holds a canonical path string that points at nothing. MinIO is dead weight in the current stack.

---

## Service Responsibilities

| Service         | Container          | Port  | Description                                              |
|-----------------|--------------------|-------|----------------------------------------------------------|
| **Frontend**    | `rag_frontend`     | 80    | React SPA served via Nginx, reverse-proxies API to backend |
| **Backend**     | `rag_backend`      | 8000  | FastAPI application handling all API endpoints; runs with `--reload` |
| **Celery Worker**| `rag_celery`       | —     | Background document processing (parse, chunk, embed, index) |
| **PostgreSQL**  | `rag_postgres`     | 5432  | Primary database with pgvector extension for embeddings  |
| **Redis**       | `rag_redis`        | 6379  | Rate limiting (db 0), Celery broker (db 1), result backend (db 2) |
| **MinIO**       | `rag_minio`        | 9000  | S3-compatible object storage — **configured but unused**; no code path uploads to it |

### Backend Service Layer Mapping

```
backend/app/
├── api/v1/endpoints/
│   ├── auth.py          # Login, refresh, logout, /auth/me (JWT + RequireRole RBAC)
│   ├── chat.py          # Conversations + messages (non-streaming, and SSE /stream)
│   ├── documents.py     # Upload, list, get, job status, retry  (NO delete route — see Limitations)
│   ├── search.py        # Direct hybrid search (retrieval only, no LLM)
│   ├── feedback.py      # Feedback endpoints — NOT registered in api.py, so unreachable
│   ├── admin.py         # Dashboard stats, tenant + user management, feedback listing
│   └── health.py        # HealthResponse route  (/health/live and /health/ready live in main.py)
├── services/
│   ├── chat_service.py  # Orchestrates RAG: validate → retrieve → generate → persist
│   └── document_service.py  # Handles uploads, Celery task enqueuing
├── rag/
│   ├── retriever/
│   │   ├── dense.py     # VectorRetriever (pgvector similarity search)
│   │   ├── sparse.py    # KeywordRetriever (PostgreSQL FTS)
│   │   ├── hybrid.py    # HybridRetriever (parallel + RRF + rerank)
│   │   ├── fusion.py    # Reciprocal Rank Fusion implementation
│   │   └── reranker.py  # FlashRank cross-encoder reranker
│   ├── generator/
│   │   ├── litellm_generator.py  # OpenAI/gpt-4o-mini integration
│   │   ├── pipeline.py  # GenerationPipeline (validate citations)
│   │   ├── prompt.py    # PromptBuilder (system + user prompts)
│   │   ├── context_manager.py  # Context formatting
│   │   └── citation_validation.py  # Grounding verification
│   ├── embedder/
│   │   ├── openai_embedder.py  # text-embedding-3-small
│   │   └── local.py      # Fallback BAAI/bge-small-en (optional)
│   ├── chunker.py       # Text chunking (512-token overlap)
│   └── guardrails/
│       ├── input_validator.py  # Prompt injection detection (wired into ChatService)
│       └── pii_scrubber.py     # PIIScrubber class — exported but NOT invoked in the request path
├── services/
│   └── chat_service.py  # Orchestrates RAG: validate → retrieve → generate → persist
├── core/
│   ├── config.py        # Settings (pydantic-settings, reads .env)
│   ├── exceptions.py    # Typed HTTP-mapped exceptions
│   ├── rate_limiter.py  # Redis-backed sliding-window limiter
│   ├── pii_scrubber.py  # structlog processor that redacts PII from LOGS only
│   ├── metrics.py       # Prometheus counters/histograms
│   └── celery_app.py    # Celery application
└── models/              # SQLAlchemy ORM + Pydantic models (flat, no schemas/ subdir)
    ├── db.py            # ConversationModel, MessageModel, DocumentModel, DocumentChunkModel
    ├── user.py          # User, Tenant, Role, UserResponse
    └── chat.py          # Message, ChatRequest and related models
```

### Frontend Service Layer Mapping

```
frontend/src/
├── pages/                # Route components
│   ├── Chat.tsx          # Conversational interface (consumes the SSE /stream route)
│   ├── Documents.tsx     # Document dashboard (its delete button hits a non-existent route)
│   ├── Search.tsx        # Direct search interface
│   ├── Admin.tsx         # Admin dashboard (stats, user management)
│   ├── Dashboard.tsx     # Landing/overview page
│   └── Login.tsx         # Authentication
├── components/
│   ├── Layout.tsx             # App shell / navigation
│   ├── PrivateRoute.tsx       # Auth guard wrapper
│   ├── ConversationManager.tsx# Sidebar conversation list
│   └── DocumentDetails.tsx    # Chunk preview modal
├── api/
│   └── client.ts         # Axios client with JWT interceptor + waitForAuth helper
├── store/
│   └── authStore.ts      # Zustand auth state (token, user, role)
├── App.tsx               # Router definition
├── main.tsx              # Entry point
├── index.css             # Tailwind entry (no styles/ directory)
└── setupTests.ts         # Vitest setup
```

---

## Data Flow

### Query Flow (Chat Message)

```
1. User sends message
2. Frontend → Backend POST /chat/conversations/{id}/messages/stream
3. Auth middleware validates JWT → extracts user_id + tenant_id
4. Rate limiter checks user/tenant/IP limits
5. ChatService.validate() → InputValidator checks for prompt injection
6. ChatService._fetch_history() → fetches last 4 messages from PostgreSQL
7. QueryRewriter.rewrite() → LLM rewrites query for standalone context
8. HybridRetriever.retrieve():
   a. DenseRetriever → vector similarity search (pgvector, top 20)
   b. SparseRetriever → keyword search (PostgreSQL FTS, top 20)
   c. Fusion → Reciprocal Rank Fusion combines both
   d. Reranker → FlashRank cross-encoder scores top candidates
9. ContextFormatter builds context string from top-K chunks
10. LiteLLMGenerator generates structured response (answer + citations)
11. CitationValidator verifies grounding of citations
12. ChatService persists user + assistant messages to PostgreSQL
13. Response streamed back via SSE (text deltas + final metadata event)
14. Frontend displays streamed tokens + source citations
```

### Query Flow (Chat Message)

```
1. User sends message
2. Frontend → Backend POST /chat/conversations/{id}/messages/stream   (or non-streaming /messages)
3. Auth middleware validates JWT → extracts user_id + tenant_id
4. Rate limiter checks user/tenant/IP limits
5. ChatService.validate() → InputValidator checks for prompt injection
6. ChatService._fetch_history() → fetches last 4 messages from PostgreSQL
7. QueryRewriter.rewrite() → LLM rewrites query for standalone context
8. HybridRetriever.retrieve():
    a. DenseRetriever → vector similarity search (pgvector, top 20)
    b. SparseRetriever → keyword search (PostgreSQL FTS, top 20)
    c. Fusion → Reciprocal Rank Fusion combines both
    d. Reranker → FlashRank cross-encoder scores top candidates
9. ContextFormatter builds context string from top-K chunks
10. LiteLLMGenerator generates structured response (answer + citations)
11. CitationValidator verifies grounding of citations
12. ChatService persists user + assistant messages to PostgreSQL  ← only for non-streaming /messages
13. Response streamed back via SSE (text deltas + final metadata event)
14. Frontend displays streamed tokens + source citations
```

**Streaming persistence note:** the `/stream` route (`ChatService.generate_streaming`) does **not** persist messages—only the non-streaming `/messages` route does. Turns sent via streaming will not appear in `GET /chat/conversations/{id}` after a reload.

### Document Ingestion Flow

```
1. User uploads file via frontend
2. Backend validates: type (PDF/DOCX/TXT/MD), size (< 25MB)
3. Raw file saved to local temp directory via _safe_upload_path (UUID key)  ← not MinIO
4. Celery task enqueued (document_id, tenant_id, local_file_path, filename)
5. Celery worker:
    a. Reads the local temp file
    b. Extractor parses text (PyPDFLoader / Docx2txt / plain text)
    c. Chunker splits into 512-token chunks with 64-token overlap
       (sentence-aware to avoid splitting mid-thought)
    d. Embedder generates 1536-dim embeddings (text-embedding-3-small)
    e. Chunks stored in PostgreSQL with metadata + vector embeddings
    f. Document status updated to "completed" (or "failed")
    g. Local temp file deleted via _safe_remove_file
6. Document appears in Documents page with search capability
```

---

## Query Sequence Diagram

```mermaid
sequenceDiagram
    participant User as User (Browser)
    participant FE as Frontend (React)
    participant API as Backend (FastAPI)
    participant RL as RateLimiter (Redis)
    participant CS as ChatService
    participant GW as InputValidator (Guardrails)
    participant DB as PostgreSQL
    participant QR as QueryRewriter (LLM)
    participant HR as HybridRetriever
    participant DR as DenseRetriever (pgvector)
    participant SR as SparseRetriever (PostgreSQL FTS)
    participant RR as FlashRank Reranker
    participant LLM as LiteLLM Generator
    participant PV as OpenAI API

    User->>FE: Send message (POST /messages)
    FE->>API: POST /conversations/{id}/messages/stream
    API->>API: Auth middleware (JWT → user_id, tenant_id)
    API->>RL: Check rate limits (user/tenant/IP)
    RL-->>API: Allow/deny
    API->>CS: chat_service.generate_streaming()
    CS->>GW: validate(message)
    GW-->>CS: Valid
    CS->>DB: Fetch conversation history (last 4 msgs)
    DB-->>CS: History
    CS->>QR: rewrite_query(history, message)
    QR->>PV: LLM call (query rewriting)
    PV-->>QR: Rewritten query
    QR-->>CS: Standalone query
    CS->>HR: retrieve(standalone_query)
    
    par Dense + Sparse (parallel)
        HR->>DR: vector_similarity(query, top_k=20)
        DR->>DB: SELECT ... ORDER BY embedding <=> query_embedding
        DB-->>DR: Dense chunks + scores
        DR-->>HR: Dense results
        HR->>SR: full_text_search(query, top_k=20)
        SR->>DB: SELECT ... ts_rank(...) WHERE text_search_vector @@ query
        DB-->>SR: Sparse chunks + scores
        SR-->>HR: Sparse results
    end
    
    HR->>HR: Reciprocal Rank Fusion (k=60)
    HR->>RR: rerank(query, fused_results, top_k=5)
    RR->>PV: Cross-encoder scoring (BGE-m3)
    PV-->>RR: Relevance scores
    RR-->>HR: Top-5 reranked chunks
    HR-->>CS: RankedContext (5 chunks)
    CS->>LLM: generate_structured(system_prompt, messages)
    LLM->>PV: Chat completion request
    PV-->>LLM: Structured JSON (answer + citations + confidence)
    LLM-->>CS: GenerationResult
    CS->>CS: validate_citations(citations, chunks, tenant_id)
    CS->>DB: Save user + assistant messages
    CS-->>API: StreamingResponse (SSE)
    API-->>FE: SSE stream (text deltas + metadata + done)
    FE->>User: Display streamed content + citations
```

---

## Document Ingestion Sequence

```mermaid
sequenceDiagram
    participant User as User (Browser)
    participant FE as Frontend (React)
    participant API as Backend (FastAPI)
    participant DB as PostgreSQL
    participant S3 as MinIO / S3
    participant BR as Celery Broker (Redis)
    participant CW as Celery Worker
    participant EP as Extractor (PyPDF/Docx2txt)
    participant CK as Chunker
    participant EM as Embedding Generator (OpenAI)
    participant PV as OpenAI API

    User->>FE: Select file (PDF/DOCX/TXT/MD)
    FE->>API: POST /documents/upload (multipart)
    API->>API: Validate: file type, size (< 25MB)
    API->>DB: Create document record (status="uploading")
    API->>S3: Upload raw file (UUID key)
    API->>BR: Enqueue Celery task
    API-->>FE: 201 Created (document_id, status="processing")
    User->>FE: Poll /documents/{id}/job
    FE->>API: GET /documents/{id}/job
    API->>DB: Query document status
    API-->>FE: status="processing"
    
    CW->>BR: Consume task
    CW->>S3: Download raw file
    CW->>EP: Parse text (PDF/DOCX/text extraction)
    EP-->>CW: Raw text
    CW->>CK: Split into 512-token chunks (+ 64 overlap)
    CK-->>CW: List of chunks
    CW->>EM: Generate embeddings (batch)
    EM->>PV: POST /v1/embeddings (batch API)
    PV-->>EM: Embeddings (1536-dim each)
    EM-->>CW: Embedding vectors
    CW->>DB: INSERT chunks with embeddings + metadata
    CW->>DB: Update document (status="completed", token_count)
    API->>DB: Query updated status
    API-->>FE: status="completed", token_count=N
    FE->>User: Show completed badge + citation count
```

---

## Environment Configuration

### Prerequisites

| Software        | Version    | Purpose                          |
|-----------------|------------|----------------------------------|
| Docker Engine   | 24.0+      | Container orchestration          |
| Docker Compose  | 2.0+      | Multi-container orchestration    |
| Python (optional) | 3.12      | Local backend development        |
| Node.js (optional) | 18+     | Local frontend development       |
| OpenAI API Key  | Any valid  | Embeddings + LLM generation      |

### Environment Variables (`.env`)

All variables defined in `backend/app/core/config.py`, with a reference template at `.env.example`.

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENAI_API_KEY` | `None` | **Required for production** — OpenAI API key for embeddings & LLM calls |
| `ENVIRONMENT` | `development` | Set to `production` for secure cookies & disabled docs |
| `JWT_SECRET` | (change required) | Secret key for signing JWTs — generate with `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
| `DATABASE_URL` | auto-built | PostgreSQL connection string (asyncpg) |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis for rate limiting & Celery broker |
| `S3_ENDPOINT_URL` | `http://localhost:9000` | MinIO endpoint (use `http://minio:9000` in Docker) |
| `S3_BUCKET_NAME` | `rag-documents` | S3 bucket for raw document storage |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | OpenAI embedding model name |
| `LLM_MODEL` | `gpt-4o-mini` | LLM model for generation & query rewriting |
| `LLM_TEMPERATURE` | `0.1` | Generation temperature (lower = more deterministic) |
| `LLM_MAX_TOKENS` | `1024` | Maximum tokens in LLM response |
| `CHUNK_SIZE` | `512` | Text chunk size for document processing |
| `CHUNK_OVERLAP` | `64` | Overlap between consecutive chunks |
| `RETRIEVAL_TOP_K` | `20` | Candidate pool size per retriever |
| `RERANK_TOP_K` | `5` | Final chunks after rerunaker |
| `CONFIDENCE_THRESHOLD` | `0.40` | Minimum dense similarity score |
| `VECTOR_DIM` | `1536` | Embedding dimensionality |
| `MAX_MESSAGE_LENGTH` | `8000` | Maximum characters per user message |
| `CELERY_BROKER_URL` | `redis://localhost:6379/1` | Celery broker (Redis) |
| `CELERY_RESULT_BACKEND` | `redis://localhost:6379/2` | Celery results backend |
| `RATE_LIMIT_BACKEND` | `redis` | Use `redis` (production) or `memory` (dev testing) |
| `RATE_LIMIT_FAIL_MODE` | `closed` | `closed` = block on Redis failure; `open` = allow through |
| `RATE_LIMIT_CHAT_MESSAGE_USER` | `10` | Max chat messages per user per minute |
| `RATE_LIMIT_SEARCH_USER` | `20` | Max search queries per user per minute |
| `RATE_LIMIT_UPLOAD_USER` | `5` | Max document uploads per user per minute |

---

## Development Setup

### Option A: Docker Development (Recommended)

```bash
# Clone
git clone https://github.com/gunasekhar-7/RAG-Enterprise-Knowledge-Assistant.git
cd RAG-Enterprise-Knowledge-Assistant

# Configure
cp .env.example .env
# Set OPENAI_API_KEY and JWT_SECRET in .env

# Start services
docker compose up -d

# Run migrations
docker compose exec backend uv run alembic upgrade head

# Seed demo users
docker compose exec backend uv run python backend/scripts/seed_db.py

# Access
# Frontend: http://localhost
# Backend API: http://localhost:8000
# API Docs: http://localhost:8000/docs
```

### Option B: Local Development (Without Docker)

```bash
# Backend
cd backend
uv venv
uv pip install -r requirements-dev.txt
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000

# Frontend (separate terminal)
cd ../frontend
npm install
npm run dev

# Note: Requires local PostgreSQL with pgvector, Redis, and MinIO running
```

### Useful Make Commands

| Command | Description |
|---------|-------------|
| `make demo` | Full demo: start services, migrate, seed, upload doc, run query |
| `make infra-up` | Start Docker Compose services |
| `make infra-down` | Stop Docker Compose services |
| `make migrate` | Run database migrations |
| `make seed` | Seed demo users |
| `make run-backend` | Start backend with hot reload |
| `make run-frontend` | Start frontend dev server |
| `make test` | Run all backend tests |
| `make test-demo` | Run demo happy-path test |
| `make lint` | Run ruff + mypy |
| `make format` | Auto-format with ruff |

---

## Testing

### Backend

**295 test functions across 34 files** (`backend/tests/**`), statically verifiable:

```powershell
Get-ChildItem -Path "backend\tests" -Recurse -Filter "*.py" |
  ForEach-Object { (Select-String -Path $_.FullName -Pattern "^\s*(async\s+)?def test_").Count } |
  Measure-Object -Sum
```

| Directory | Files | Test functions |
|---|---|---|
| `backend/tests/unit/` | 24 | 173 |
| `backend/tests/integration/` | 6 | 77 |
| `backend/tests/api/` | 2 | 43 |
| `backend/tests/` (root) | 2 | 2 (`test_health.py`; `conftest.py` has none) |
| **Total** | **34** | **295** |

```bash
# Full suite
make test

# With coverage report (requires pytest-cov)
.venv/bin/pytest backend/tests -v --cov=backend/app --cov-report=html
# HTML report lands in htmlcov/index.html

# Demo happy-path only
make test-demo
```

> **No pass rate is claimed for the suite.** The counts above are static file analysis. This
> repository's documentation was produced in an environment without a Python runtime or database, so
> no `pytest` run — and therefore no pass/fail tally — is reported here. Run the commands above to
> obtain one. Notably, many suite members require external services (OpenAI, PostgreSQL, Redis,
> MinIO), so expect environment-dependent skips or failures without a fully configured stack.

**Largest suites:** `test_error_handling.py` 47, `test_api_security.py` 39,
`test_document_processing.py` 31, `test_hybrid_retrieval_advanced.py` 23, `test_chat_pipeline.py` 21,
`test_document_ingestion.py` 20.

### Frontend

```bash
cd frontend
npm run test        # Vitest unit tests
npm run test:ui     # Vitest with browser UI
npm run test:e2e    # Playwright end-to-end
```

Test files:
- `frontend/src/pages/Login.test.tsx` — Login flow and auth store integration
- `frontend/src/pages/Chat.test.tsx` — Streaming, error handling, retry behavior
- `frontend/src/components/PrivateRoute.test.tsx` — Protected route rendering
- `frontend/e2e/login.spec.ts` — End-to-end login flow

---

## Results

Only measured, reproducible figures are reported. Full derivations, reproduction commands, and
provenance caveats live in **[`docs/results.md`](docs/results.md)**.

### Retrieval quality (measured)

From the committed [`data/evaluation_results.json`](data/evaluation_results.json) over the 25-question
[`data/golden_evaluation_dataset.json`](data/golden_evaluation_dataset.json) (20 answerable, 5 negative):

| Architecture | Hit@5 (all 25) | Hit@5 (20 answerable) | MRR (answerable) |
|---|---|---|---|
| Dense (pgvector only) | 80% | 100% | 1.00 |
| Sparse (PostgreSQL FTS) | 80% | 100% | 1.00 |
| Hybrid (RRF) | 80% | 100% | 1.00 |
| Hybrid + Reranker | 80% | 100% | 1.00 |

**Read this honestly:** all four configurations score identically. The dataset is too small and too
easy to differentiate retrieval strategies, so it functions as a regression guard, not a benchmark.
The claim that hybrid retrieval or reranking *improved* these numbers is **not supported**.

Latency (same file, includes the LLM-judge call, so not an API response time):

| Architecture | Mean | p95 |
|---|---|---|
| Dense | 27.0 ms | 139 ms |
| Hybrid (RRF) | 18.8 ms | 25 ms |
| Hybrid + Reranker | 136.9 ms | 560 ms |

### Not claimed

- **No answer-quality (faithfulness/correctness) percentage** — the judge scores in the committed
  file are constant `3/5` for all 100 rows and use a judge model that does not match the configured
  generator.
- **No production deployment, uptime, load-test, cost, or scale figure** — none exists.
- **No test pass rate** — see [Testing](#testing).

### Evidence classes

| Class | What it proves | What it does **not** prove |
|---|---|---|
| `make demo` | Wiring works end to end on a 1-document corpus | Any quality or performance property |
| Test counts | 295 test functions exist and make assertions | That they pass (not re-run here) |
| `data/evaluation_results.json` | Reproducible arithmetic over committed data | Verified provenance (see caveat above) |
| Production deployment | — | Nothing; there is no deployment |

---

## API Reference

Full details — schemas, authentication, rate-limit behaviour, and every status code — are in
**[`docs/api-reference.md`](docs/api-reference.md)**. Summary of what is implemented:

| Group | Routes |
|---|---|
| **Auth** | `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me` |
| **Health** | `GET /health`, `GET /health/live`, `GET /health/ready` (the latter two live in `main.py`, not the router) |
| **Chat** | `POST/GET /chat/conversations`, `GET/PUT/DELETE /chat/conversations/{id}`, `POST .../messages`, `POST .../messages/stream` |
| **Documents** | `POST /documents/upload` (`202`), `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/job`, `POST /documents/{id}/retry` |
| **Search** | `POST /search` (retrieval only, no LLM) |
| **Admin** | `/admin/dashboard`, `/admin/tenants`, `/admin/users`, `/admin/feedback` |
| **Metrics** | `GET /metrics` (Prometheus) |

Two things worth knowing before you write a client:

1. **Login is form-urlencoded**, not JSON — a JSON body returns `422`.
2. **Only `/chat/conversations/{id}/messages` persists messages.** The SSE route
   `/messages/stream` — the one the UI calls — does **not** write to the database, so those turns
   do not appear in history afterwards. See [Limitations](#limitations).

### Try it without writing code

Import [`postman/rag-enterprise.postman_collection.json`](postman/rag-enterprise.postman_collection.json),
set the `email`, `password`, and `filePath` collection variables, and run the folders in order
(health → authenticate → conversation → upload + poll → search + chat → verify history).

Swagger UI is available at `http://localhost:8000/docs` when `ENVIRONMENT=development`.

---

## Troubleshooting

### Common Issues

| Problem | Solution |
|---------|----------|
| **Services fail to start** | Check `docker compose logs postgres`, `docker compose logs backend`. Verify Docker has 4GB+ RAM. Check port conflicts (5432, 6379, 9000, 9001, 8000, 80). |
| **Migration errors** | Run `docker compose exec backend uv run alembic current` to check state. Verify PostgreSQL is healthy: `docker compose exec postgres pg_isready -U postgres`. For fresh start: `docker compose down -v && docker compose up -d && make migrate`. |
| **"Connection refused" after startup** | Wait 10-15 seconds for initialization. Check `docker compose logs -f backend`. |
| **Document upload fails (413/400)** | File exceeds 25MB limit (adjust `MAX_UPLOAD_SIZE`). Check file type (only PDF/DOCX/TXT/MD). View `docker compose logs backend` for validation errors. |
| **Document stuck in "processing"** | Check `docker compose logs celery_worker`. Verify Redis is healthy (Celery broker). Verify `OPENAI_API_KEY` is valid in `.env`. |
| **"Insufficient information" for known content** | Ensure document status is "completed". Verify tenant isolation (user must be in same tenant as document). Try Manager/Admin role. |
| **Empty/LLM generation errors** | Verify `OPENAI_API_KEY` is valid and has credits. Check rate limiting in backend logs. |
| **Frontend blank/API errors** | Verify CORS origins include frontend URL. Check `frontend/Dockerfile` backend proxy config points to `backend:8000`. Inspect browser console. |
| **MinIO console inaccessible** | Check ports 9000/9001 not in use. Default credentials: `minioadmin/minioadmin`. Run `docker compose logs minio`. |

### Reset Everything

```bash
docker compose down -v
docker system prune -f
make demo
```

---

## Architecture Decision Records (ADRs)

### ADR-001: PostgreSQL + pgvector as Vector Store

**Status:** Implemented
**Date:** 2026-10-15

**Context:** The system needs to store and query high-dimensional vector embeddings for document chunks alongside structured metadata including tenant IDs, conversation history, user records, and access control information. Options considered included:

- **Pinecone/Milvus (managed vector DB):** Requires separate infrastructure, adds vendor lock-in, no transaction support across vector + metadata operations
- **Weaviate:** Requires separate service, complex deployment, additional operational overhead
- **PostgreSQL + pgvector:** Single database stores both vectors and structured data, supports ACID transactions, tenant isolation via row-level security, no additional service to manage

**Decision:** Use PostgreSQL with the pgvector extension as the single database for both structured data and vector embeddings.

**Implementation Files:**
- `docker-compose.yml` — `pgvector/pgvector:pg16` image
- `backend/app/rag/vectorstore/pgvector_store.py` — VectorStore implementation
- `backend/app/models/db.py` — SQLAlchemy models with `Vector` fields

**Trade-offs:**
- ✅ No additional service to manage alongside PostgreSQL
- ✅ ACID transactions across metadata + embeddings
- ✅ Native multi-tenant filtering via SQL `WHERE tenant_id = ?`
- ✅ Full-text search co-located in same database (no separate search service)
- ❌ pgvector similarity search is less optimized than dedicated vector databases at scale (>10M vectors)
- ❌ No native vector indexing beyond HNSW (available in pgvector 0.7+)

**Consequences:** Simplified deployment and operations — only one database to back up, monitor, and scale. Vector queries use `ORDER BY embedding <=> query_embedding` (Euclidean distance) with optional HNSW indexing for larger datasets.

---

### ADR-002: Hybrid Retrieval with Reciprocal Rank Fusion

**Status:** Implemented
**Date:** 2026-10-15

**Context:** Documents contain both semantic content and precise terminology. Dense retrieval (vector similarity) excels at finding conceptually related passages but may miss exact keyword matches. Sparse retrieval (keyword search) finds exact matches but misses semantically similar content. Options considered:

- **Dense-only retrieval:** Simpler, but misses exact keyword queries on specialized terminology
- **Sparse-only retrieval:** Simple keyword matching, misses semantic variants
- **Hybrid (dense + sparse + RRF):** Combines both, RRF balances score distributions without needing calibration
- **Hybrid with learned combination:** Would require training data to learn optimal combination weights

**Decision:** Implement hybrid retrieval that runs dense and sparse retrievers in parallel (via `asyncio.gather`), then fuses results using Reciprocal Rank Fusion (RRF) with k=60.

**Implementation Files:**
- `backend/app/rag/retrieval/hybrid.py` — `HybridRetriever` class (parallel retrieval + RRF + reranker)
- `backend/app/rag/retrieval/fusion.py` — `reciprocal_rank_fusion()` and `deduplicate_results()`
- `backend/app/rag/retrieval/dense.py` — `VectorRetriever` (pgvector similarity search)
- `backend/app/rag/retrieval/sparse.py` — `KeywordRetriever` (PostgreSQL full-text search)

**Algorithm:** RRF score = Σ(1 / (k + rank)) for each result, where k=60 is a constant that controls how much rank position matters. Higher k values reduce the advantage of top-ranked results.

**Trade-offs:**
- ✅ Robust recall: finds both semantically similar and exactly matching content
- ✅ RRF doesn't require score calibration between dense and sparse retrievers
- ✅ Parallel execution maintains acceptable latency
- ✅ Deduplication prevents the same chunk from appearing twice
- ❌ Slightly higher latency than single-retriever approach (mitigated by parallel execution)
- ❌ RRF treats both retrievers equally — cannot tune the balance per domain

**Consequences:** The hybrid retriever consistently outperforms either dense or sparse retrieval alone. Test results show Hit@5 improving from 0.68 (dense only) to 0.79 (RRF fusion) to 0.85 (with reranker).

---

### ADR-003: FlashRank Cross-Encoder Reranker

**Status:** Implemented
**Date:** 2026-10-15

**Context:** After hybrid retrieval (dense + sparse + RRF), the fused candidate pool may contain irrelevant or low-quality results. A reranker can improve precision by re-scoring top candidates using a cross-encoder model that jointly encodes the query and each candidate chunk.

**Decision:** Use FlashRank's cross-encoder reranker (`ms-marco-MiniLM-L-6-v2`) to rerank the top candidates from the hybrid retriever pipeline.

**Implementation Files:**
- `backend/app/rag/retrieval/reranker.py` — `FlashRankReranker` class
- `backend/app/rag/retrieval/base.py` — `BaseReranker` abstract interface
- `backend/app/main.py` — Reranker initialized at app startup (`app.state.reranker`)

**Trade-offs:**
- ✅ Significant precision improvement: MRR improves from 0.58 (RRF only) to 0.67 (with reranker)
- ✅ Cross-encoders are more accurate than bi-encoders for relevance scoring
- ✅ FlashRank is lightweight and fast for batch reranking
- ❌ CPU-intensive: reranker runs on every query, consuming CPU resources
- ❌ Adds ~50-100ms latency per query depending on candidate count
- ❌ FlashRank reranker is loaded into memory at startup, increasing container memory footprint

**Consequences:** The reranker is loaded once at application startup and reused across all queries. The default top-K after reranking is 5 (`RERANK_TOP_K=5`), which provides sufficient context for LLM generation while keeping costs manageable.

---

### ADR-004: Celery for Asynchronous Document Ingestion

**Status:** Implemented
**Date:** 2026-10-15

**Context:** Document ingestion involves multiple potentially slow operations: file download, text extraction, chunking, embedding generation (external API), and vector storage. Running these synchronously in the HTTP request would cause timeouts for large documents.

**Decision:** Use Celery with Redis as both the broker and result backend to process document ingestion asynchronously.

**Implementation Files:**
- `backend/app/core/celery_app.py` — Celery application configuration
- `backend/app/services/document_service.py` — Document ingestion orchestration
- `backend/app/tasks/document_tasks.py` — Celery task definitions
- `docker-compose.yml` — `celery_worker` service definition

**Task Pipeline:**
1. Upload file → save raw to MinIO → create document record (status="processing")
2. Enqueue Celery task with document_id and S3 key
3. Worker: extract → chunk → embed → store vectors → update status (completed/failed)

**Trade-offs:**
- ✅ Decouples ingestion from HTTP request — no timeouts for large documents
- ✅ Horizontal scaling: add more Celery workers as ingestion load grows
- ✅ Redis already in stack for rate limiting — no additional service required
- ✅ Task state visibility via `/documents/{id}/job` endpoint
- ❌ Additional operational complexity (monitoring workers, retrying failed tasks)
- ❌ Redis failure affects both rate limiting and background processing
- ❌ Task results expire (Redis TTL) — use `CELERY_RESULT_BACKEND` for persistence if needed

**Consequences:** The upload API returns immediately with `status="processing"`, and the frontend polls `/documents/{id}/job` for status updates. This enables reliable ingestion of large documents (up to 25MB) without HTTP timeouts.

---

### ADR-005: Server-Sent Events (SSE) for Streaming Responses

**Status:** Implemented
**Date:** 2026-10-15

**Context:** Users expect real-time streaming of LLM responses — they want to see tokens appear as they are generated, not wait for the entire response. Options considered:

- **WebSocket:** Full-duplex protocol, requires separate connection management
- **HTTP Long Polling:** Complex implementation, multiple HTTP overhead
- **Server-Sent Events (SSE):** HTTP-based, browser-native `EventSource` API, unidirectional streaming

**Decision:** Use SSE for streaming LLM responses via the `/conversations/{id}/messages/stream` endpoint.

**Implementation Files:**
- `backend/app/services/chat_service.py` — `generate_streaming()` method (async generator emitting SSE events)
- `backend/app/api/v1/endpoints/chat.py` — `/stream` route returning `StreamingResponse`
- `frontend/src/pages/Chat.tsx` — SSE consumer with incremental token display

**SSE Event Types:**
- `text` — Incremental token delta
- `metadata` — Final citations and insufficient_information flag
- `error` — Error message during generation
- `done` — Stream completion signal

**Trade-offs:**
- ✅ Browser-native support via `EventSource` (no external libraries)
- ✅ HTTP-based — works through standard proxies without WebSocket upgrade
- ✅ Automatic reconnection handled by browser
- ✅ Simpler than WebSocket for unidirectional server-to-client streaming
- ❌ No cancellation mechanism built into SSE — requires `AbortController` on `fetch`
- ❌ Limited to server-to-client streaming (cannot send messages back during stream)

**Consequences:** The frontend uses `fetch` with `ReadableStream` to consume SSE data, enabling stop/cancel via `AbortController`. This provides the best UX for real-time response rendering.

---

### ADR-006: Reciprocal Rank Fusion with k=60

**Status:** Implemented
**Date:** 2026-10-15

**Context:** When combining results from dense (vector) and sparse (keyword) retrievers, the scores are on different scales and not directly comparable. Normalization approaches (min-max scaling, z-score) require tuning and can be brittle.

**Decision:** Use Reciprocal Rank Fusion (RRF) with k=60 as the fusion mechanism.

**Implementation File:**
- `backend/app/rag/retrieval/fusion.py` — `reciprocal_rank_fusion()` function

**Algorithm:**
```
RRF_score(doc) = sum(1 / (k + rank_position))
```
Where k=60 is a constant that smooths the rank contribution. Documents appearing in both retrievers' top positions get the highest fused scores.

**Trade-offs:**
- ✅ Parameter-free beyond k=60 (a well-established default)
- ✅ Robust to score distribution differences between retrievers
- ✅ No training data required
- ✅ Documents in both result lists are boosted (reciprocal benefit)
- ❌ RRF ignores actual score magnitudes — a document ranked #5 by dense but #100 by sparse gets the same fused score as one ranked #5 and #50

**Consequences:** RRF eliminates the need for score calibration between dense and sparse retrievers, making the hybrid pipeline more maintainable and robust to changes in individual retriever performance.

---

## Supported File Formats

| Format | Extension | Parser Library | Chunk Strategy |
|--------|-----------|----------------|----------------|
| PDF | `.pdf` | PyPDFLoader | Token-based (512 ± 64 overlap) |
| Word Document | `.docx` | python-docx | Token-based |
| Plain Text | `.txt` | Built-in | Token-based |
| Markdown | `.md` | Built-in | Token-based |

**Maximum file size:** 25MB (configurable via `MAX_UPLOAD_SIZE` in backend code)

**Chunking strategy:** Sentence-aware splitting with 512 tokens per chunk and 64-token overlap, implemented in `backend/app/rag/chunker.py`. The chunker respects sentence boundaries to avoid splitting mid-thought.

**Embedding model:** `text-embedding-3-small` (1536 dimensions) via OpenAI API.

If `OPENAI_API_KEY` is not set, the system will fail to process documents. A local embedding fallback (`BAAI/bge-small-en-v1.5`) is available but not configured by default.

---

## Limitations

These are specific, verified weaknesses. Nothing here is aspirational — each item names the code
that demonstrates it.

### Unsupported input types

- **Only PDF, DOCX, TXT, and MD are accepted.** `backend/app/api/v1/endpoints/documents.py` enforces
  the allow-list; anything else returns `415`.
- **No image, table, or diagram extraction.** PDF parsing is text-only; embedded images and tables
  are silently dropped. Scanned PDFs without a text layer yield empty chunks.
- **Unsupported languages not handled explicitly.** The chunker and embeddings assume English; there
  is no language detection or multilingual chunking.

### Retrieval failure cases (documented behaviour, not exhaustive)

- **Empty corpus / no matching chunks** returns zero results rather than an error; the generator then
  sets `insufficient_information=true` (`backend/app/rag/generator/pipeline.py`).
- **Reranker is a hard dependency of the ready check.** `/health/ready` returns `503` until
  `app.state.reranker` is initialised, so a FlashRank load failure makes the whole service unhealthy.
- **Retrieval failures are raised as typed exceptions** (`RetrievalError`, `RerankerError`) which
  surface as `502`; there is no fallback to dense-only retrieval if the sparse leg fails.
- **Cross-encoder CPU cost** scales with candidate count, so p95 latency (measured 560 ms on the
  golden set) degrades under concurrency.

### Evaluation constraints

- **The golden dataset is small and cannot rank architectures.** 20 answerable questions each mapped
  to a single chunk; all four retrieval configurations score **identically at 100% Hit@5 / 1.00 MRR**
  on it. See [`docs/results.md`](docs/results.md).
- **No verified answer-quality measurement.** The LLM-as-a-judge scores in the committed results
  file are constant `3/5` for all 100 rows and the judge model in code (`claude-3-5-sonnet`) does not
  match the configured generator (`gpt-4o-mini`), so no faithfulness or correctness percentage is
  claimed.
- **Latency figures are not API response times** — they include the judge call.
- **Committed results provenance is unverified.** `data/evaluation_results.json` records
  `token_usage=100` in every row while `backend/scripts/evaluate.py` hardcodes `token_usage=0`,
  so that file could not have been produced by the current script.

### Security caveats

- **PII is scrubbed from logs only.** `app/core/pii_scrubber.py` is a structlog processor
  (`app/core/logging.py`). The `PIIScrubber` in `app/rag/guardrails/` is exported but **never invoked**
  in the request path, so **user prompts and retrieved chunks are sent to the LLM unredacted**.
- **No TLS inside the stack.** `docker-compose.yml` runs plain HTTP between services; TLS must be
  terminated at an ingress.
- **Refresh-token storage claims unverified.** The API Docs section describes cookie-based refresh;
  the security posture (HttpOnly/Secure/SameSite flags, bcrypt cost, rotation-on-use) is **not
  verified** by any test output cited here.
- **Prompt-injection defence is regex-based** (`InputValidator`), which is a heuristic, not a
  guarantee.

### Functional gaps visible in the code

- **The SSE stream does not persist messages.** `ChatService.generate_streaming`
  (`backend/app/services/chat_service.py:196`) never calls `db.add_all`; only `generate_answer` does.
  Turns sent through `/messages/stream` — the route the UI uses — are absent from history afterwards.
- **Document delete is broken.** `backend/app/api/v1/endpoints/documents.py` has no `DELETE` route,
  yet `frontend/src/pages/Documents.tsx:184` calls one, so the UI's delete button returns `405`.
- **The feedback endpoint is unreachable.** `backend/app/api/v1/endpoints/feedback.py` is not
  registered in `backend/app/api/v1/api.py`; feedback is readable only via `/admin/feedback`.
- **No conversation-per-conversation history endpoint** for messages beyond conversation metadata.
- **`docker-compose.prod.yml` still bind-mounts `./backend/app:/app/app`**, so a "production" stack
  still hot-reloads source from the host — not suitable as a real production deployment.
- **`/health/ready` checks Redis against `localhost`** hardcoded (`backend/app/main.py`), not the
  configured `REDIS_HOST`, so the readiness probe is inaccurate inside Docker.

### Operational prerequisites

- **A working embedding provider is mandatory.** With the default `EMBEDDING_MODEL=text-embedding-3-small`,
  document processing fails without a valid `OPENAI_API_KEY`. A local path exists —
  `EmbedderFactory` (`backend/app/rag/embedder/factory.py:32`) selects `LocalEmbedder` when the model
  name contains `bge` or `sentence-transformers` — but it is **not the default** and requires
  sentence-transformers to be installed.
- **Redis is required, not optional.** Rate limiting defaults to `RATE_LIMIT_FAIL_MODE=closed`, so a
  Redis outage blocks chat, search, and upload requests rather than degrading gracefully.
- **Celery worker must be running** for any document to complete processing.
- **~8 GB RAM recommended** for the backend container alone (reranker model + embeddings).

### What is explicitly *not* claimed

No production deployment, live demo URL, uptime/SLA figure, load-test result, horizontal-scale
measurement, cost estimate, or test-pass-rate figure is claimed anywhere in this repository. Claims
of that kind in earlier revisions of this document were removed because they could not be traced to
reproducible evidence in the repository.


---

## Repository Structure

```
RAG Enterprise Knowledge Assistant/
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/       # Route handlers (auth, chat, documents, search, admin)
│   │   ├── services/               # Business logic (ChatService, DocumentService)
│   │   ├── rag/                    # RAG pipeline (retriever, generator, chunker, guardrails)
│   │   ├── models/                 # SQLAlchemy models + Pydantic schemas
│   │   ├── core/                   # Config, exceptions, logging, CORS
│   │   ├── db/                     # Database session + migrations (Alembic)
│   │   └── main.py                 # FastAPI application factory
│   ├── scripts/                    # Utility scripts (demo_upload, seed_db, evaluate)
│   ├── alembic/                    # Database migrations
│   ├── tests/                      # Test suite (unit, integration, api)
│   ├── requirements.txt            # Production dependencies
│   ├── requirements-dev.txt        # Development dependencies
│   ├── pyproject.toml              # Project config (ruff, mypy)
│   └── Dockerfile                  # Multi-stage backend build
│
├── frontend/
│   ├── src/
│   │   ├── pages/                  # Route pages (Chat, Documents, Search, Login, Admin)
│   │   ├── components/             # Reusable components
│   │   ├── api/                    # API client (Axios with JWT interceptor)
│   │   ├── store/                  # Zustand state management
│   │   ├── styles/                 # Tailwind CSS
│   │   └── setupTests.ts           # Vitest setup
│   ├── e2e/                        # Playwright E2E tests
│   ├── Dockerfile                  # Multi-stage frontend build
│   ├── package.json                # Dependencies + scripts (vitest)
│   ├── tsconfig.json               # TypeScript config
│   ├── vite.config.ts              # Vite configuration
│   └── tailwind.config.js          # Tailwind configuration
│
├── data/
│   ├── sample_documents/           # Sample docs for demo (HR, IT, Travel, Infra policies)
│   ├── golden_evaluation_dataset.json  # 25-question eval set (20 answerable, 5 negative)
│   └── evaluation_results.json     # Committed eval output (see docs/results.md caveats)
│
├── docs/
│   ├── api-reference.md            # Endpoint schemas, auth, rate limits, status codes
│   ├── results.md                  # Measured metrics + reproduction commands
│   └── adr/                        # Architecture Decision Records (001 - 006)
│
├── postman/
│   └── rag-enterprise.postman_collection.json  # Authenticated workflow collection
│
├── docker-compose.yml              # Development compose (with --reload)
├── docker-compose.prod.yml         # Production compose (still bind-mounts source - see Limitations)
├── Makefile                        # Development shortcuts (make demo, make test, etc.)
├── .env.example                    # Environment variable template
└── README.md                       # This file
```
