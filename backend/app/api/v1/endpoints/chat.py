import uuid
from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402
from sqlalchemy.future import select  # noqa: E402

from app.api.dependencies.auth import get_current_user, get_tenant_filters
from app.api.dependencies.rate_limit_checker import check_chat_message_limit
from app.db.session import get_db_session  # noqa: E402
from app.models.db import ConversationModel, MessageModel  # noqa: E402
from app.models.user import UserResponse
from app.rag.generator.base import GenerationResult  # noqa: E402
from app.services.chat_service import ChatService  # noqa: E402


class ChatRequest(BaseModel):
    message: str = Field(..., description="The user's input query.")


class ConversationResponse(BaseModel):
    conversation_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    conversations: list[ConversationResponse]
    total: int


router = APIRouter()


@router.post("/conversations", response_model=ConversationResponse, status_code=201)
async def create_conversation(
    current_user: UserResponse = Depends(get_current_user),  # noqa: ARG001
    db: AsyncSession = Depends(get_db_session),
):
    """
    Start a new chat session.
    """
    new_conv = ConversationModel(
        tenant_id=current_user.tenant_id, user_id=current_user.id, title="New Chat"
    )
    db.add(new_conv)
    await db.commit()
    await db.refresh(new_conv)
    return ConversationResponse(
        conversation_id=new_conv.id,
        title=new_conv.title,
        created_at=new_conv.created_at,
        updated_at=new_conv.updated_at,
    )


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
    limit: int = Query(50, ge=1, le=100, description="Maximum number of conversations to return"),
    offset: int = Query(0, ge=0, description="Number of conversations to skip"),
):
    """
    List conversations for the current user with pagination.
    """
    # Base query for conversations belonging to the current user and tenant
    query = select(ConversationModel).where(
        ConversationModel.tenant_id == current_user.tenant_id,
        ConversationModel.user_id == current_user.id,
    ).order_by(ConversationModel.updated_at.desc())

    # Get total count
    count_query = select(func.count()).select_from(ConversationModel).where(
        ConversationModel.tenant_id == current_user.tenant_id,
        ConversationModel.user_id == current_user.id,
    )
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # Apply pagination
    paginated_query = query.limit(limit).offset(offset)
    result = await db.execute(paginated_query)
    conversations = result.scalars().all()

    # Convert to response model
    conversation_responses = [
        ConversationResponse(
            conversation_id=conv.id,
            title=conv.title,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )
        for conv in conversations
    ]

    return ConversationListResponse(conversations=conversation_responses, total=total)


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(
    conversation_id: uuid.UUID,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Get a specific conversation by ID.
    """
    # Verify conversation ownership and tenant isolation
    stmt = select(ConversationModel).where(
        ConversationModel.id == conversation_id,
        ConversationModel.tenant_id == current_user.tenant_id,
        ConversationModel.user_id == current_user.id,
    )
    result = await db.execute(stmt)
    conversation = result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    return ConversationResponse(
        conversation_id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


@router.put("/conversations/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    conversation_id: uuid.UUID,
    title: str = Body(..., embed=True),
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Update the title of a conversation.
    """
    # Verify conversation ownership and tenant isolation
    stmt = select(ConversationModel).where(
        ConversationModel.id == conversation_id,
        ConversationModel.tenant_id == current_user.tenant_id,
        ConversationModel.user_id == current_user.id,
    )
    result = await db.execute(stmt)
    conversation = result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    # Update title
    conversation.title = title
    conversation.updated_at = datetime.utcnow()  # This will trigger the onupdate in the model? We set it explicitly to be safe.
    await db.commit()
    await db.refresh(conversation)

    return ConversationResponse(
        conversation_id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: UserResponse = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Delete a conversation and all its messages.
    """
    # Verify conversation ownership and tenant isolation
    stmt = select(ConversationModel).where(
        ConversationModel.id == conversation_id,
        ConversationModel.tenant_id == current_user.tenant_id,
        ConversationModel.user_id == current_user.id,
    )
    result = await db.execute(stmt)
    conversation = result.scalar_one_or_none()
    if not conversation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    # Delete messages for this conversation first
    delete_messages_stmt = delete(MessageModel).where(MessageModel.conversation_id == conversation_id)
    await db.execute(delete_messages_stmt)

    # Delete the conversation
    delete_conversation_stmt = delete(ConversationModel).where(ConversationModel.id == conversation_id)
    await db.execute(delete_conversation_stmt)

    await db.commit()
    return None


@router.post("/conversations/{conversation_id}/messages", response_model=GenerationResult)
async def send_message(  # type: ignore
    conversation_id: uuid.UUID,
    req: ChatRequest,
    request: Request,
    current_user: UserResponse = Depends(get_current_user),  # noqa: ARG001
    tenant_filters: dict = Depends(get_tenant_filters),
    db: AsyncSession = Depends(get_db_session),
    _: None = Depends(check_chat_message_limit),
):
    """
    Send a message to an existing conversation.
    Executes the full RAG pipeline (Retrieval + Generation) with multi-turn memory.
    """
    service = ChatService(db=db, current_user=current_user, tenant_filters=tenant_filters, reranker=request.app.state.reranker)
    result = await service.generate_answer(conversation_id, req)
    return result


@router.post("/conversations/{conversation_id}/messages/stream")
async def send_message_stream(  # type: ignore
    conversation_id: uuid.UUID,
    req: ChatRequest,
    request: Request,
    current_user: UserResponse = Depends(get_current_user),  # noqa: ARG001
    tenant_filters: dict = Depends(get_tenant_filters),
    db: AsyncSession = Depends(get_db_session),
    _: None = Depends(check_chat_message_limit),
):
    """
    Send a message to an existing conversation and stream the response.
    Executes the full RAG pipeline (Retrieval + Generation) with multi-turn memory.
    Streams answer tokens and emits a final metadata event with citations.
    Does NOT make a second full LLM call for citations - uses already-retrieved context.
    """
    service = ChatService(db=db, current_user=current_user, tenant_filters=tenant_filters, reranker=request.app.state.reranker)
    streaming_response = await service.generate_streaming(conversation_id, req)
    return streaming_response
