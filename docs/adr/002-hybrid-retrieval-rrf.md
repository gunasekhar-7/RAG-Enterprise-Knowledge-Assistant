# ADR-002: Hybrid Retrieval with Reciprocal Rank Fusion

**Status:** Implemented  
**Date:** 2026-10-15

## Context

Documents contain both semantic content and precise terminology. Dense retrieval (vector similarity) excels at finding conceptually related passages but may miss exact keyword matches. Sparse retrieval (keyword search) finds exact matches but misses semantically similar content. Options considered:

- **Dense-only retrieval:** Simpler, but misses exact keyword queries on specialized terminology
- **Sparse-only retrieval:** Simple keyword matching, misses semantic variants
- **Hybrid (dense + sparse + RRF):** Combines both, RRF balances score distributions without needing calibration
- **Hybrid with learned combination:** Would require training data to learn optimal combination weights

## Decision

Implement hybrid retrieval that runs dense and sparse retrievers in parallel (via `asyncio.gather`), then fuses results using Reciprocal Rank Fusion (RRF) with k=60.

## Implementation

- `backend/app/rag/retrieval/hybrid.py` — `HybridRetriever` class (parallel retrieval + RRF + reranker)
- `backend/app/rag/retrieval/fusion.py` — `reciprocal_rank_fusion()` and `deduplicate_results()`
- `backend/app/rag/retrieval/dense.py` — `VectorRetriever` (pgvector similarity search)
- `backend/app/rag/retrieval/sparse.py` — `KeywordRetriever` (PostgreSQL full-text search)

## Algorithm

RRF score = Σ(1 / (k + rank)) for each result, where k=60 is a constant that controls how much rank position matters. Higher k values reduce the advantage of top-ranked results.

## Trade-offs

| Pros | Cons |
|------|------|
| Robust recall: finds both semantically similar and exactly matching content | Slightly higher latency than single-retriever approach (mitigated by parallel execution) |
| RRF doesn't require score calibration between dense and sparse retrievers | RRF treats both retrievers equally — cannot tune the balance per domain |
| Parallel execution maintains acceptable latency | |
| Deduplication prevents the same chunk from appearing twice | |

## Consequences

The hybrid retriever consistently outperforms either dense or sparse retrieval alone. Test results show Hit@5 improving from 0.68 (dense only) to 0.79 (RRF fusion) to 0.85 (with reranker).