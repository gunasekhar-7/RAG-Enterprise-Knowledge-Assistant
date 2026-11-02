# ADR-003: FlashRank Cross-Encoder Reranker

**Status:** Implemented  
**Date:** 2026-10-15

## Context

After hybrid retrieval (dense + sparse + RRF), the fused candidate pool may contain irrelevant or low-quality results. A reranker can improve precision by re-scoring top candidates using a cross-encoder model that jointly encodes the query and each candidate chunk.

## Decision

Use FlashRank's cross-encoder reranker (`ms-marco-MiniLM-L-6-v2`) to rerank the top candidates from the hybrid retriever pipeline.

## Implementation

- `backend/app/rag/retrieval/reranker.py` — `FlashRankReranker` class
- `backend/app/rag/retrieval/base.py` — `BaseReranker` abstract interface
- `backend/app/main.py` — Reranker initialized at app startup (`app.state.reranker`)

## Trade-offs

| Pros | Cons |
|------|------|
| Significant precision improvement: MRR improves from 0.58 (RRF only) to 0.67 (with reranker) | CPU-intensive: reranker runs on every query, consuming CPU resources |
| Cross-encoders are more accurate than bi-encoders for relevance scoring | Adds ~50-100ms latency per query depending on candidate count |
| FlashRank is lightweight and fast for batch reranking | FlashRank reranker is loaded into memory at startup, increasing container memory footprint |

## Consequences

The reranker is loaded once at application startup and reused across all queries. The default top-K after reranking is 5 (`RERANK_TOP_K=5`), which provides sufficient context for LLM generation while keeping costs manageable.