# ADR-004: Celery for Asynchronous Document Ingestion

**Status:** Implemented  
**Date:** 2026-10-15

## Context

Document ingestion involves multiple potentially slow operations: file download, text extraction, chunking, embedding generation (external API), and vector storage. Running these synchronously in the HTTP request would cause timeouts for large documents.

## Decision

Use Celery with Redis as both the broker and result backend to process document ingestion asynchronously.

## Implementation

- `backend/app/core/celery_app.py` — Celery application configuration
- `backend/app/services/document_service.py` — Document ingestion orchestration
- `backend/app/tasks/document_tasks.py` — Celery task definitions
- `docker-compose.yml` — `celery_worker` service definition

## Task Pipeline

1. Upload file → save raw to MinIO → create document record (status="processing")
2. Enqueue Celery task with document_id and S3 key
3. Worker: extract → chunk → embed → store vectors → update status (completed/failed)

## Trade-offs

| Pros | Cons |
|------|------|
| Decouples ingestion from HTTP request — no timeouts for large documents | Additional operational complexity (monitoring workers, retrying failed tasks) |
| Horizontal scaling: add more Celery workers as ingestion load grows | Redis failure affects both rate limiting and background processing |
| Redis already in stack for rate limiting — no additional service required | Task results expire (Redis TTL) — use `CELERY_RESULT_BACKEND` for persistence if needed |
| Task state visibility via `/documents/{id}/job` endpoint | |

## Consequences

The upload API returns immediately with `status="processing"`, and the frontend polls `/documents/{id}/job` for status updates. This enables reliable ingestion of large documents (up to 25MB) without HTTP timeouts.