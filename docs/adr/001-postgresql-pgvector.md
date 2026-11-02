# ADR-001: PostgreSQL + pgvector as Vector Store

**Status:** Implemented  
**Date:** 2026-10-15

## Context

The system needs to store and query high-dimensional vector embeddings for document chunks alongside structured metadata including tenant IDs, conversation history, user records, and access control information. Options considered included:

- **Pinecone/Milvus (managed vector DB):** Requires separate infrastructure, adds vendor lock-in, no transaction support across vector + metadata operations
- **Weaviate:** Requires separate service, complex deployment, additional operational overhead
- **PostgreSQL + pgvector:** Single database stores both vectors and structured data, supports ACID transactions, tenant isolation via row-level security, no additional service to manage

## Decision

Use PostgreSQL with the pgvector extension as the single database for both structured data and vector embeddings.

## Implementation

- `docker-compose.yml` — `pgvector/pgvector:pg16` image
- `backend/app/rag/vectorstore/pgvector_store.py` — VectorStore implementation
- `backend/app/models/db.py` — SQLAlchemy models with `Vector` fields

## Trade-offs

| Pros | Cons |
|------|------|
| No additional service to manage alongside PostgreSQL | pgvector similarity search is less optimized than dedicated vector databases at scale (>10M vectors) |
| ACID transactions across metadata + embeddings | No native vector indexing beyond HNSW (available in pgvector 0.7+) |
| Native multi-tenant filtering via SQL `WHERE tenant_id = ?` | |
| Full-text search co-located in same database (no separate search service) | |

## Consequences

Simplified deployment and operations — only one database to back up, monitor, and scale. Vector queries use `ORDER BY embedding <=> query_embedding` (Euclidean distance) with optional HNSW indexing for larger datasets.