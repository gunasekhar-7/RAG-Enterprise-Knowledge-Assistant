import uuid
from datetime import UTC, datetime

import aiofiles
import structlog
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import RequireRole, get_current_user
from app.api.dependencies.rate_limit_checker import check_document_upload_limit
from app.core.audit import log_audit_event
from app.core.exceptions import (
    DatabaseError,
    DocumentParsingError,
    DocumentTooLargeError,
    DuplicateDocumentError,
    EmptyDocumentError,
    UnsupportedDocumentTypeError,
)
from app.db.session import get_db_session
from app.ingestion.validator import FileValidator
from app.models.db import DocumentModel
from app.models.user import Role, UserResponse
from app.tasks.document_tasks import _safe_upload_path, process_document_task

logger = structlog.get_logger(__name__)

router = APIRouter()


class DocumentResponse(BaseModel):
    document_id: uuid.UUID
    filename: str
    status: str
    created_at: datetime
    token_count: int
    processing_started_at: datetime | None = None
    processing_completed_at: datetime | None = None
    error_message: str | None = None


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(  # type: ignore
    request: Request,
    file: UploadFile = File(...),
    current_user: UserResponse = Depends(RequireRole(Role.MANAGER)),  # Only managers+ can upload
    db: AsyncSession = Depends(get_db_session),
    _: None = Depends(check_document_upload_limit),
):
    """
    Upload a document for processing.
    The document will be chunked, embedded, and stored asynchronously under the user's tenant.
    """
    content = await file.read()
    if not content:
        raise EmptyDocumentError(filename=file.filename)

    max_size = 25 * 1024 * 1024
    if len(content) > max_size:
        raise DocumentTooLargeError(size_bytes=len(content), max_bytes=max_size, filename=file.filename)

    # Validate file type
    validator = FileValidator(max_file_size_bytes=max_size)
    try:
        sanitized_filename, doc_type, mime_type, sha256_hash = validator.validate(file.filename or "unknown", content)
    except Exception:
        raise UnsupportedDocumentTypeError(
            detected_type=file.content_type or "unknown",
            filename=file.filename,
            allowed_types=["PDF", "DOCX", "TXT", "MD"],
        )

    # Check for duplicate document within the same tenant (same SHA256 hash)
    stmt = select(DocumentModel).where(
        DocumentModel.tenant_id == current_user.tenant_id,
        DocumentModel.sha256_hash == sha256_hash,
        DocumentModel.status.in_(["completed", "processing"]),
    )
    result = await db.execute(stmt)
    existing_doc = result.scalar_one_or_none()
    if existing_doc:
        raise DuplicateDocumentError(
            "Document with identical content already exists",
            filename=existing_doc.filename,
        )

    try:
        # Create a temp file to pass to celery worker
        # Use dedicated temp directory with safe unique path
        file_path = _safe_upload_path(sanitized_filename)

        async with aiofiles.open(file_path, 'wb') as out_file:
            await out_file.write(content)

    except Exception as e:
        raise DocumentParsingError(filename=file.filename, reason=f"Failed to save file: {e}")

    # Create initial document record with status "queued"
    doc_id = uuid.uuid4()
    doc = DocumentModel(
        id=doc_id,
        tenant_id=current_user.tenant_id,
        filename=sanitized_filename,
        file_size_bytes=len(content),
        mime_type=mime_type,
        sha256_hash=sha256_hash,
        status="queued",
        token_count=0,
        storage_key=f"{current_user.tenant_id}/{doc_id}"
    )
    db.add(doc)
    # Audit log for document upload
    await log_audit_event(
        db,
        action_type="document_upload",
        user_id=current_user.id,
        tenant_id=current_user.tenant_id,
        details={
            "document_id": str(doc.id),
            "filename": doc.filename,
            "file_size_bytes": doc.file_size_bytes,
            "mime_type": doc.mime_type,
            "status": doc.status,
        },
    )
    try:
        await db.commit()
        await db.refresh(doc)
    except Exception as e:
        raise DatabaseError(message="Failed to create document record", operation="commit", details={"error": str(e)})

    # Queue the celery task
    process_document_task.delay(str(doc.id), str(current_user.tenant_id), file_path, sanitized_filename, request_id=request.state.request_id)

    return DocumentResponse(
        document_id=doc.id,  # type: ignore
        filename=doc.filename,  # type: ignore
        status=doc.status,  # type: ignore
        created_at=doc.created_at,  # type: ignore
        token_count=doc.token_count,  # type: ignore
    )


@router.get("", response_model=list[DocumentResponse])
async def list_documents(  # type: ignore
    skip: int = 0,
    limit: int = 100,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    List documents owned by or accessible to the current user's tenant.
    """
    stmt = (
        select(DocumentModel)
        .where(DocumentModel.tenant_id == current_user.tenant_id)
        .offset(skip)
        .limit(limit)
    )
    result = await db.execute(stmt)
    docs = result.scalars().all()
    return [
        DocumentResponse(
            document_id=d.id,  # type: ignore
            filename=d.filename,  # type: ignore
            status=d.status,  # type: ignore
            created_at=d.created_at,  # type: ignore
            token_count=d.token_count,  # type: ignore
            processing_started_at=d.processing_started_at,  # type: ignore
            processing_completed_at=d.processing_completed_at,  # type: ignore
            error_message=d.error_message,  # type: ignore
        )
        for d in docs
    ]


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(  # type: ignore
    document_id: uuid.UUID,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Check the status and metadata of a specific document.
    """
    stmt = select(DocumentModel).where(
        DocumentModel.id == document_id, DocumentModel.tenant_id == current_user.tenant_id
    )
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentResponse(
        document_id=doc.id,  # type: ignore
        filename=doc.filename,  # type: ignore
        status=doc.status,  # type: ignore
        created_at=doc.created_at,  # type: ignore
        token_count=doc.token_count,  # type: ignore
        processing_started_at=doc.processing_started_at,  # type: ignore
        processing_completed_at=doc.processing_completed_at,  # type: ignore
        error_message=doc.error_message,  # type: ignore
    )


@router.get("/{document_id}/job", response_model=DocumentResponse)
async def get_document_job(  # type: ignore
    document_id: uuid.UUID,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Get the processing status and progress for a document.
    
    Returns detailed information about the document processing job including:
    - Current status (queued, processing, completed, failed)
    - Progress information (token count, error messages)
    - Timestamps for when processing started and completed
    """
    stmt = select(DocumentModel).where(
        DocumentModel.id == document_id, DocumentModel.tenant_id == current_user.tenant_id
    )
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    # Build detailed job status response
    job_status = DocumentResponse(
        document_id=doc.id,
        filename=doc.filename,
        status=doc.status,
        created_at=doc.created_at,
        token_count=doc.token_count,
        processing_started_at=doc.processing_started_at,
        processing_completed_at=doc.processing_completed_at,
        error_message=doc.error_message,
    )

    # Add progress-specific fields
    job_status.extra = {
        "document_id": str(doc.id),
        "storage_key": doc.storage_key,
        "elapsed_seconds": None,
    }

    # Calculate elapsed time if processing started
    if doc.processing_started_at:
        from datetime import datetime
        started = doc.processing_started_at
        now = datetime.now(UTC) if started.tzinfo else datetime.now()
        if isinstance(started, datetime) and started.tzinfo:
            elapsed = now - started
            job_status.extra["elapsed_seconds"] = int(elapsed.total_seconds())
        elif isinstance(started, datetime):
            elapsed = now - started.replace(tzinfo=UTC)
            job_status.extra["elapsed_seconds"] = int(elapsed.total_seconds())

    return job_status


@router.post("/{document_id}/retry", response_model=DocumentResponse)
async def retry_document(  # type: ignore
    document_id: uuid.UUID,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Retry processing of a failed document.
    
    This endpoint allows users to retry processing of documents that have failed
    during initial processing. The document must be in a failed state and owned
    by the current user's tenant.
    """
    stmt = select(DocumentModel).where(
        DocumentModel.id == document_id,
        DocumentModel.tenant_id == current_user.tenant_id,
        DocumentModel.status == "failed"  # Only allow retry of failed documents
    )
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()

    if not doc:
        raise HTTPException(status_code=404, detail="Document not found or cannot be retried.")

    # Reset the document to queued status for retry
    doc.status = "queued"
    doc.processing_started_at = None
    doc.processing_completed_at = None
    doc.error_message = None
    doc.token_count = 0

    # Reset storage key if needed
    if doc.status != "queued" and doc.storage_key:
        # If there was a storage key, we might need to regenerate it
        doc.storage_key = f"{current_user.tenant_id}/{doc.id}"

    await db.commit()
    await db.refresh(doc)

    # Audit log for document retry
    await log_audit_event(
        db,
        action_type="document_retry",
        user_id=current_user.id,
        tenant_id=current_user.tenant_id,
        details={
            "document_id": str(doc.id),
            "filename": doc.filename,
            "retry_reason": "user_initiated",
        },
    )

    # Requeue the celery task for retry
    process_document_task.delay(str(doc.id), str(current_user.tenant_id), None, doc.filename)

    return DocumentResponse(
        document_id=doc.id,
        filename=doc.filename,
        status=doc.status,
        created_at=doc.created_at,
        token_count=doc.token_count,
        processing_started_at=doc.processing_started_at,
        processing_completed_at=doc.processing_completed_at,
        error_message=doc.error_message,
    )
