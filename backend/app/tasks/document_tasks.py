import asyncio
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

import structlog
from sqlalchemy import func
from sqlalchemy.future import select

from app.core.celery_app import celery_app
from app.core.logging_utils import bind_request_context
from app.core.metrics import (
    TENANT_DOC_OPERATIONS,
    TENANT_ESTIMATED_COST_MILLIDOLS,
    TOKEN_USAGE_TOTAL,
)
from app.db.session import AsyncSessionLocal
from app.ingestion.pipeline import DocumentIngestionPipeline
from app.models.db import DocumentModel
from app.rag.chunker import DocumentChunker
from app.rag.embedder.factory import EmbedderFactory
from app.rag.retrieval.sparse import PostgresFTSStore
from app.rag.vectorstore.pgvector_store import ChunkORM, PGVectorStore

# Dead-letter queue name for failed document processing tasks
logger = structlog.get_logger(__name__)

DL_QUEUE = "document_processing_failed"

# Valid state transitions
VALID_TRANSITIONS = {
    "queued": ["processing"],
    "processing": ["completed", "failed"],
    "completed": [],  # Terminal state
    "failed": ["processing"],  # Allow retry
    "deleted": [],  # Terminal state
}

# Dedicated temporary directory for uploads (configured at module load)
_TEMP_UPLOAD_DIR: Path | None = None


def _get_temp_upload_dir() -> Path:
    """Get or create the dedicated temporary upload directory."""
    global _TEMP_UPLOAD_DIR
    if _TEMP_UPLOAD_DIR is None:
        # Use system temp with a fixed subdirectory for our app
        _TEMP_UPLOAD_DIR = Path(tempfile.gettempdir()) / "rag_uploads"
        _TEMP_UPLOAD_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    return _TEMP_UPLOAD_DIR


def _safe_upload_path(filename: str) -> Path:
    """
    Generate a safe unique upload path within the temp directory.

    Uses UUID for uniqueness and validates the final path is within the temp directory.
    """
    temp_dir = _get_temp_upload_dir()
    safe_name = f"{uuid.uuid4()}_{filename}"
    file_path = temp_dir / safe_name

    # Ensure resolved path is within temp directory (prevents traversal)
    try:
        file_path.resolve().relative_to(temp_dir.resolve())
    except ValueError:
        raise ValueError(f"Generated path escapes temp directory: {file_path}")

    return file_path


def _validate_transition(current_status: str, new_status: str) -> None:
    """Validate that a state transition is allowed."""
    allowed = VALID_TRANSITIONS.get(current_status, [])
    if new_status not in allowed:
        raise ValueError(f"Invalid state transition: {current_status} -> {new_status}. Allowed: {allowed}")


def _sanitize_error(error: Exception) -> str:
    """Sanitize error message for frontend display - no secrets, stack traces, or internal details."""
    error_str = str(error)
    # Remove potential secrets (API keys, tokens, etc.)
    import re
    # Remove patterns that look like API keys
    error_str = re.sub(r'(sk|pk|api)[-_]?[a-zA-Z0-9]{20,}', '[REDACTED]', error_str)
    # Remove URLs with credentials
    error_str = re.sub(r'https?://[^:]+:[^@]+@', 'https://[REDACTED]:[REDACTED]@', error_str)
    # Truncate to reasonable length
    return error_str[:500]


async def _process_document_async(
    document_id: str,
    tenant_id: str,
    file_path: Path,
    filename: str,
    request_id: str | None = None,
) -> None:
    """
    Process document asynchronously.

    Args:
        document_id: UUID of the document record
        tenant_id: Tenant UUID
        file_path: Path to the temporary uploaded file (guaranteed within temp dir)
        filename: Original sanitized filename for metadata
        request_id: Request ID for correlation across API and worker
    """
    # Bind correlation context for this log operation
    context = bind_request_context(request_id=request_id, tenant_id=tenant_id)
    logger = structlog.get_logger()
    logger.info("async_processing_started", document_id=document_id, temp_path=str(file_path))

    try:
        # Validate and read file content asynchronously
        if not file_path or not Path(file_path).exists():
            raise FileNotFoundError(f"Upload file not found at path: {file_path}")

        import aiofiles
        async with aiofiles.open(file_path, "rb") as f:
            content = await f.read()

        pipeline = DocumentIngestionPipeline()
        parsed_doc = await pipeline.process(
            filename=filename,
            content=content,
            tenant_id=tenant_id,
        )

        embedder = await EmbedderFactory.get_embedder()
        chunker = DocumentChunker()
        chunks = chunker.chunk_document(parsed_doc, tenant_id=tenant_id, embedding_model_name=embedder.model_name)

        embeddings = await embedder.embed_batch([c.text for c in chunks])
        for c, emb in zip(chunks, embeddings, strict=False):
            c.embedding = emb

        async with AsyncSessionLocal() as db:
            # Check if document already has chunks (idempotency for retries)
            existing_chunks_count = await db.scalar(
                select(func.count()).select_from(ChunkORM).where(ChunkORM.document_id == uuid.UUID(document_id))
            )
            if existing_chunks_count and existing_chunks_count > 0:
                logger.info("document_already_has_chunks_skipping", document_id=document_id, existing_chunks=existing_chunks_count)
                # Update document status to completed if not already
                stmt = select(DocumentModel).where(DocumentModel.id == uuid.UUID(document_id))
                result = await db.execute(stmt)
                doc = result.scalar_one_or_none()
                if doc and doc.status != "completed":
                    _validate_transition(doc.status, "completed")
                    doc.status = "completed"
                    doc.processing_completed_at = datetime.now(UTC)
                    doc.error_message = None
                    await db.commit()
                # Record that this tenant already had chunks (idempotent)
                TENANT_DOC_OPERATIONS.labels(tenant_id=tenant_id, operation="process").inc()
                return

        store = PGVectorStore(db)
        fts_store = PostgresFTSStore(db)

        # Insert chunks and update document status in a single transaction
        await store.batch_insert(chunks)
        await fts_store.add_documents(chunks)

        # Update Document status
        stmt = select(DocumentModel).where(DocumentModel.id == uuid.UUID(document_id))
        result = await db.execute(stmt)
        doc = result.scalar_one_or_none()
        if doc:
            _validate_transition(doc.status, "completed")
            doc.status = "completed"
            doc.token_count = sum(c.metadata.token_count for c in chunks) if chunks else 0
            doc.file_size_bytes = parsed_doc.metadata.file_size_bytes
            doc.mime_type = parsed_doc.metadata.mime_type
            doc.sha256_hash = parsed_doc.metadata.sha256_hash
            doc.storage_key = parsed_doc.storage_key
            doc.processing_completed_at = datetime.now(UTC)
            doc.error_message = None
            await db.commit()
            # Record successful document processing per tenant
            TENANT_DOC_OPERATIONS.labels(tenant_id=tenant_id, operation="process").inc()
            # Record token usage if embeddings were generated
            if embedder and embeddings:
                total_embedding_tokens = sum(
                    getattr(emb, 'size', 0) for emb in embeddings if hasattr(emb, 'size')
                )
                TOKEN_USAGE_TOTAL.labels(model_name=embedder.model_name, token_type="input").inc(total_embedding_tokens)
            # Estimate cost (in millidollars - approximate: ~0.1 millidollar per 1000 tokens)
            estimated_cost = max(1, total_embedding_tokens // 1000)  # 1 millidollar per ~1000 tokens
            TENANT_ESTIMATED_COST_MILLIDOLS.labels(tenant_id=tenant_id).inc(estimated_cost)
            logger.info("async_processing_completed", document_id=document_id)
        else:
            logger.error("document_not_found_for_status_update", document_id=document_id)

    except Exception as e:
        logger.error("async_processing_failed", document_id=document_id, error=str(e))
        sanitized_error = _sanitize_error(e)
        async with AsyncSessionLocal() as db:
            stmt = select(DocumentModel).where(DocumentModel.id == uuid.UUID(document_id))
            result = await db.execute(stmt)
            doc = result.scalar_one_or_none()
            if doc:
                try:
                    _validate_transition(doc.status, "failed")
                except ValueError:
                    # If already failed or in terminal state, just update error
                    pass
                doc.status = "failed"
                doc.processing_completed_at = datetime.now(UTC)
                doc.error_message = sanitized_error
                await db.commit()
        # Re-raise to signal failure to caller
        raise
    finally:
        # Cleanup temp file - idempotent, does not mask original exception
        await _safe_remove_file(file_path)


async def _safe_remove_file(file_path: Path) -> None:
    """Remove file idempotently, logging but not raising errors."""
    try:
        if file_path and file_path.exists():
            # Verify path is still within our temp directory before deletion
            temp_dir = _get_temp_upload_dir()
            try:
                file_path.resolve().relative_to(temp_dir.resolve())
                file_path.unlink()
                logger.debug("temp_file_cleaned_up", path=str(file_path))
            except ValueError:
                logger.warning("temp_file_cleanup_skipped_path_traversal", path=str(file_path))
    except OSError as e:
        logger.warning("temp_file_cleanup_failed", path=str(file_path), error=str(e))
    except Exception as e:
        logger.error("temp_file_cleanup_unexpected_error", path=str(file_path), error=str(e))


# Dead-letter queue name for failed document processing tasks
logger = structlog.get_logger(__name__)

DL_QUEUE = "document_processing_failed"

# Celery task configuration with retry policy:
# - Transient errors: exponential backoff with jitter (60s, 120s, 180s, max 300s)
# - Permanent errors: task fails after max_retries=3; document marked as 'failed'
# - Dead-letter queue: failed tasks published to 'document_processing_failed' queue for inspection
@celery_app.task(
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
)
def process_document_task(
    self,
    document_id: str,
    tenant_id: str,
    file_path: str,
    filename: str,
    request_id: str | None = None,
    sanitized_error: str | None = None,
) -> None:
    """
    Celery task to process a document.

    Uses asyncio.run() with a fresh event loop for each task execution.
    This is safe for Celery's prefork worker model as each task gets its own loop.

    Retry policy:
    - Transient errors: exponential backoff with jitter
      - Attempt 1: 60s delay
      - Attempt 2: 120s delay (60 * 2)
      - Attempt 3: 180s delay (60 * 3), max 300s with jitter
    - Permanent errors: task fails after max_retries=3; document status marked as 'failed'
    - Dead-letter queue: failed tasks published to 'document_processing_failed' queue for inspection

    The task idempotently handles retries by checking if the document already
    has chunks (via ChunkORM count) before re-processing.

    Args:
        self: Celery task instance
        document_id: UUID of the document record
        tenant_id: Tenant UUID
        file_path: Path to the uploaded file
        filename: Original sanitized filename
        request_id: Request ID for correlation across API and worker
        sanitized_error: Pre-sanitized error message (for DLQ publication)
    """
    # Set context variables for structlog correlation in the worker process
    # Note: In celery workers, these are set per-task rather than per-request
    if request_id:
        # request_id_ctx_var.set(request_id)  # TODO: enable when ctx var is defined
        pass

    logger.info("celery_task_received", document_id=document_id, task_id=self.request.id, attempt=self.request.retries + 1)

    # Validate file path is within our temp directory before processing
    try:
        path = Path(file_path)
        temp_dir = _get_temp_upload_dir()
        path.resolve().relative_to(temp_dir.resolve())
    except (ValueError, OSError) as e:
        logger.error("celery_task_rejected_unsafe_path", document_id=document_id, file_path=file_path, error=str(e))
        # Publish to dead-letter queue for inspection
        self.apply_async(
            args=[document_id, tenant_id, file_path, filename],
            queue=DL_QUEUE,
            retry=False,
        )
        raise

    try:
        # Create new event loop for this task execution
        # This is safe in prefork workers as each task runs in its own process
        asyncio.run(_process_document_async(document_id, tenant_id, Path(file_path), filename, request_id=self.request.id))
    except Exception as e:
        logger.error("celery_task_failed", document_id=document_id, error=str(e), attempt=self.request.retries + 1)
        # Check if we should retry (handled by autoretry_for decorator)
        # If max retries exceeded, publish to dead-letter queue
        if self.request.retries >= self.max_retries:
            # Publish to dead-letter queue for inspection
            self.apply_async(
                args=[document_id, tenant_id, file_path, filename],
                queue=DL_QUEUE,
                retry=False,
            )
        # Re-raise to signal failure to caller (document already marked as failed in _process_document_async)
        raise


# Periodic task: detect and recover stale document processing jobs
# Runs every 5 minutes (configured in celery_app.py beat_schedule)
@celery_app.task(bind=True, max_retries=3, default_retry_delay=120, retry_backoff=True, retry_backoff_max=600, retry_jitter=True)
def detect_stale_jobs() -> None:
    """
    Periodically check for document processing jobs stuck in 'processing' state.
    
    A job is considered stale if it has been in 'processing' state for more than 30 minutes
    without updating the document status. This can happen if:
    - Celery worker crashes during processing
    - Database connection lost during processing
    - Embedding/LLM API timeout without failure handling
    
    Recovery actions:
    1. Mark the document as 'failed' with error details
    2. Publish to dead-letter queue for inspection
    3. Allow manual retry via the /documents/{id}/retry endpoint
    """
    import asyncio
    from datetime import datetime, timedelta

    from sqlalchemy import and_, select

    from app.core.logging_utils import logger
    from app.db.session import AsyncSessionLocal
    from app.models.db import DocumentModel

    # Calculate the stale threshold (30 minutes ago)
    stale_threshold = datetime.now(UTC) - timedelta(minutes=30)

    async def _mark_stale_as_failed() -> None:
        async with AsyncSessionLocal() as db:
            # Find documents in 'processing' state started before the stale threshold
            stmt = select(DocumentModel).where(
                and_(
                    DocumentModel.status == "processing",
                    DocumentModel.processing_started_at < stale_threshold,
                )
            )
            result = await db.execute(stmt)
            stale_docs = result.scalars().all()

            for doc in stale_docs:
                logger.info("detecting_stale_job", document_id=str(doc.id), filename=doc.filename,
                           started_at=doc.processing_started_at)
                # Mark as failed
                doc.status = "failed"
                doc.processing_completed_at = datetime.now(UTC)
                doc.error_message = "Document processing timed out - worker likely crashed. Retry via /documents/{id}/retry"
                doc.token_count = 0
                await db.commit()
                logger.warning("stale_job_marked_as_failed", document_id=str(doc.id))

    asyncio.run(_mark_stale_as_failed())
