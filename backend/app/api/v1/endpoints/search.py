import time
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import get_current_user, get_tenant_filters
from app.api.dependencies.rate_limit_checker import check_search_limit
from app.core.exceptions import EmbeddingError, EmptyQueryError, InvalidFiltersError, RetrievalError
from app.core.logging_utils import correlate_log
from app.core.metrics import API_REQUEST_COUNT, RETRIEVAL_LATENCY
from app.db.session import get_db_session
from app.models.user import UserResponse
from app.rag import RankedContext
from app.rag.embedder.factory import EmbedderFactory
from app.rag.retrieval.dense import VectorRetriever
from app.rag.retrieval.hybrid import HybridRetriever
from app.rag.retrieval.sparse import KeywordRetriever, PostgresFTSStore
from app.rag.vectorstore.pgvector_store import PGVectorStore

router = APIRouter()


class SearchRequest(BaseModel):
    query: str = Field(..., description="The search string")
    top_k: int = Field(5, ge=1, le=50, description="Number of results to return")
    filters: dict[str, Any] | None = Field(
        None, description="Metadata filters to apply (e.g., role, department)"
    )


@router.post("", response_model=RankedContext)
async def direct_search(  # type: ignore
    req: SearchRequest,
    request: Request,
    current_user: UserResponse = Depends(get_current_user),
    tenant_filters: dict = Depends(get_tenant_filters),
    db: AsyncSession = Depends(get_db_session),
    _: None = Depends(check_search_limit),
):
    """
    Perform a direct hybrid semantic search without LLM answer generation.
    Returns the exact document chunks and their confidence scores.
    """
    # Validate query
    if not req.query or not req.query.strip():
        raise EmptyQueryError()

    # Start timing the retrieval operation
    start_time = time.time()
    architecture = "hybrid"

    try:
        embedder = await EmbedderFactory.get_embedder()
    except Exception as e:
        raise EmbeddingError(message="Failed to initialize embedder", details={"error": str(e)})

    try:
        vector_store = PGVectorStore(db)
        dense_retriever = VectorRetriever(embedder=embedder, vector_store=vector_store)

        keyword_store = PostgresFTSStore(db)
        sparse_retriever = KeywordRetriever(keyword_store=keyword_store)

        reranker = request.app.state.reranker
        retriever = HybridRetriever(
            dense_retriever=dense_retriever, sparse_retriever=sparse_retriever, reranker=reranker
        )

        combined_filters = {
            "tenant_id": current_user.tenant_id,
            **(req.filters or {}),
            **tenant_filters,
        }

        # Execute retrieval with latency tracking
        with RETRIEVAL_LATENCY.labels(architecture=architecture).time():
            result = await retriever.retrieve(req.query, top_k=req.top_k, filters=combined_filters)

        # Record API request metric
        endpoint = request.url.path
        method = request.method
        API_REQUEST_COUNT.labels(endpoint=endpoint, method=method, status_code="200").inc()

        # Correlate the log with request ID
        correlate_log(None, "info", {"event": "search_completed", "architecture": architecture})

        return result
    except ValueError as e:
        raise InvalidFiltersError(message="Invalid filter parameters", details={"error": str(e)})
    except Exception as e:
        raise RetrievalError(message="Failed to perform search", retriever_type="hybrid", details={"error": str(e)})
