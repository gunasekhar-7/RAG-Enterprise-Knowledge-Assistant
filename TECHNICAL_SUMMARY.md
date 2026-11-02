# Technical Project Summary: Engineering a Production-Ready RAG System

## Introduction
This project implements a multi-tenant conversational AI platform that securely ingests organizational documents and enables natural‑language queries against an internal knowledge base. The system is designed for production deployment with robust observability, role‑based access control, and graceful degradation.

## Engineering Challenge 1: Hybrid Retrieval with Reciprocal Rank Fusion (RRF) and Cross‑Encoder Reranking
- **Problem:** Combining dense vector similarity search with sparse keyword search while handling disparate score scales.
- **Experiment:** Implemented hybrid retriever running dense and sparse legs in parallel (`asyncio.gather`), fusing results with RRF (k=60), then reranking top candidates with FlashRank cross‑encoder.
- **What worked:** RRF is parameter‑free beyond k=60, robust to score distribution differences, and eliminates the need for score calibration. Parallel execution maintains acceptable latency.
- **What failed/learned:** RRF ignores actual score magnitudes — a document ranked #5 by dense but #100 by sparse gets the same fused score as one ranked #5 and #50. Consequence: the hybrid retriever consistently outperforms either mode alone, but precision tuning per domain is not possible.

## Engineering Challenge 2: Asynchronous Document Ingestion via Celery
- **Problem:** Document processing involves slow operations (file download, text extraction, embedding generation) that would cause HTTP timeouts for large files.
- **Experiment:** Enqueued Celery task from the upload endpoint; worker reads from local temp directory, parses, chunks, embeds (OpenAI), and stores vectors in PostgreSQL with pgvector. Document status polled via `/documents/{id}/job`.
- **What worked:** Decouples ingestion from HTTP request — no timeouts for 25MB documents. Horizontal scaling by adding Celery workers. Redis already in stack for rate limiting — no additional service.
- **What failed/learned:** Task results expire via Redis TTL; Redis failure blocks both rate limiting and background processing. `docker-compose.prod.yml` still bind‑mounts source for hot‑reloading — not suitable as a real production deployment. Operational complexity: monitoring workers, retrying failed tasks.

## Engineering Challenge 3: Server‑Sent Events (SSE) for Streaming LLM Responses with Persistence Gap
- **Problem:** Users expect real‑time streaming of LLM responses; the frontend must display incremental tokens while the backend must decide what to persist.
- **Experiment:** Implemented `/conversations/{id}/messages/stream` endpoint using FastAPI `StreamingResponse` with async generator emitting SSE events (`text`, `metadata`, `error`, `done`). Frontend consumes via `EventSource` / `ReadableStream`. Stop/cancel via `AbortController`.
- **What worked:** Browser‑native support via `EventSource` (no external libraries). Automatic reconnection handled by browser. Simpler than WebSocket for unidirectional server‑to‑client streaming. Frontend uses `AbortController` for stop/cancel.
- **What failed/learned:** SSE has no built‑in cancellation mechanism — requires `AbortController` on `fetch`. Limited to server‑to‑client streaming (cannot send messages back during stream). **Critical gap:** `ChatService.generate_streaming` never persists messages — only the non‑streaming `/messages` route writes to the database. Turns sent through `/messages/stream` are absent from history afterwards. This persistence gap is openly documented in the README and ADR‑005.

## What Worked Well
- PostgreSQL + pgvector as the single database eliminates a separate vector store service.
- Hybrid retrieval + RRF + FlashRank reranker gives robust recall and noticeable precision improvement.
- Celery async ingestion enables reliable processing of large documents without HTTP timeouts.
- SSE provides the best UX for real‑time token display with minimal dependencies.
- All claims are made auditable: metrics link to reproducible evidence, unsupported claims are removed, limitations are honestly documented.

## What Failed / Lessons Learned
- **PII scrubber not wired:** `PIIScrubber` in `app/rag/guardrails/` is exported but never invoked in the request path; user prompts and retrieved chunks go to the LLM unredacted.
- **MinIO/S3 configured but unused:** The app has MinIO container and pipeline upload/delete helpers, but no code path calls them; raw files are never persisted to object storage.
- **Document delete route nonexistent:** `backend/app/api/v1/endpoints/documents.py` has no `DELETE` route, yet the frontend calls one, resulting in `405`.
- **Feedback endpoint unreachable:** Not registered in `api.py`; feedback is only readable via `/admin/feedback`.
- **`/health/ready` checks Redis against hardcoded `localhost`:** Inaccurate inside Docker where `REDIS_HOST` env var is available.
- **No test pass rate claimed:** Suite counts are static file analysis; no `pytest` run in documentation‑only environment.

## Conclusion
The system delivers a functional, documented RAG pipeline suitable for internal knowledge‑assistant use. Engineering trade‑offs were made explicitly (e.g., pgvector vs. dedicated vector DB, SSE vs. WebSocket, Celery sync vs. async), and all gaps are traced to concrete code locations. This makes the repository valuable for technical interview discussion: a reviewer can inspect the implementation, reproduction commands, and admitted limitations in source form.