"""Service layer for chat operations.

Extracts business logic from the API endpoints to keep routes thin and
ensure consistent behavior between regular and streaming endpoints.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import structlog

logger = structlog.get_logger(__name__)

from fastapi import HTTPException, status  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.core.config import settings
from app.core.exceptions import (
    DatabaseError,
    EmptyQueryError,
    SecurityViolationError,
    ValidationError,
)
from app.models.chat import ChatRequest, Message
from app.models.db import ConversationModel, MessageModel
from app.models.user import UserResponse
from app.rag.generator.base import GenerationResult
from app.rag.generator.context_manager import ContextFormatter
from app.rag.generator.litellm_generator import LiteLLMGenerator
from app.rag.generator.pipeline import GenerationPipeline
from app.rag.generator.prompt import PromptBuilder
from app.rag.guardrails.input_validator import InputValidator
from app.rag.retrieval.dense import VectorRetriever
from app.rag.retrieval.hybrid import HybridRetriever
from app.rag.retrieval.sparse import KeywordRetriever, PostgresFTSStore
from app.rag.vectorstore.pgvector_store import PGVectorStore


class ChatService:
    """
    Coordinates the RAG pipeline for chat messages.
    Keeps API routes thin and ensures consistent behavior between
    regular and streaming endpoints.
    """

    def __init__(
        self,
        db: AsyncSession,
        current_user: UserResponse,
        tenant_filters: dict | None = None,
        reranker: Any | None = None,
    ):
        self.db = db
        self.current_user = current_user
        self.tenant_filters = tenant_filters or {}
        self.reranker = reranker

    def _generate_title(self, message: str) -> str:
        """Generate a conversation title from the first user message."""
        # Strip whitespace and limit to 50 characters
        stripped = message.strip()
        if len(stripped) > 50:
            return stripped[:50] + "..."
        return stripped if stripped else "New Chat"

    async def _verify_conversation(self, conversation_id: uuid.UUID) -> ConversationModel:
        """Verify conversation ownership and tenant isolation."""
        stmt = select(ConversationModel).where(
            ConversationModel.id == conversation_id,
            ConversationModel.tenant_id == self.current_user.tenant_id,
        )
        conv_result = await self.db.execute(stmt)
        conversation = conv_result.scalar_one_or_none()
        if not conversation:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
        return conversation

    async def _fetch_history(self, conversation_id: uuid.UUID) -> list[Message]:
        """Fetch the last 4 messages for context window bounds."""
        stmt = select(MessageModel).where(
            MessageModel.conversation_id == conversation_id
        ).order_by(MessageModel.created_at.asc())
        result = await self.db.execute(stmt)
        db_messages = result.scalars().all()
        return [
            Message(
                id=m.id,
                conversation_id=m.conversation_id,
                role=m.role,
                content=m.content,
                created_at=m.created_at,
            )
            for m in db_messages
        ]

    async def _rewrite_query(self, recent_history: list[Message], query: str) -> str:
        """Rewrite the query using conversation history."""
        from app.rag.generator.query_rewriter import QueryRewriter
        rewriter = QueryRewriter()
        return await rewriter.rewrite(recent_history, query)

    async def _retrieve_context(
        self, standalone_query: str, recent_history: list[Message]
    ) -> any:
        """Retrieve context using the hybrid retriever."""
        from app.rag.embedder.factory import EmbedderFactory

        embedder = await EmbedderFactory.get_embedder()
        vector_store = PGVectorStore(self.db)
        dense_retriever = VectorRetriever(embedder=embedder, vector_store=vector_store)

        keyword_store = PostgresFTSStore(self.db)
        sparse_retriever = KeywordRetriever(keyword_store=keyword_store)

        reranker = self.reranker
        retriever = HybridRetriever(
            dense_retriever=dense_retriever,
            sparse_retriever=sparse_retriever,
            reranker=reranker,
        )

        combined_filters = {"tenant_id": self.current_user.tenant_id, **(self.tenant_filters or {})}
        return await retriever.retrieve(standalone_query, filters=combined_filters)

    async def generate_answer(
        self,
        conversation_id: uuid.UUID,
        req: ChatRequest,
        request_id: str | None = None,
    ) -> GenerationResult:
        """Full RAG pipeline: retrieve + generate + persist."""

        # 1. Validate input - Security guardrails
        if not req.message or not req.message.strip():
            raise EmptyQueryError()

        if len(req.message) > settings.MAX_MESSAGE_LENGTH:
            raise ValidationError(
                message=f"Message exceeds maximum length of {settings.MAX_MESSAGE_LENGTH} characters",
                field="message",
                details={"max_length": settings.MAX_MESSAGE_LENGTH, "actual_length": len(req.message)},
            )

        try:
            InputValidator().validate(req.message)
        except SecurityViolationError:
            raise
        except Exception as e:
            raise SecurityViolationError(message=str(e), violation_type="validation")

        # 2. Verify conversation ownership and tenant isolation
        conversation = await self._verify_conversation(conversation_id)

        # 3. If conversation title is still the default, update it based on the user's message
        if conversation.title == "New Chat":
            conversation.title = self._generate_title(req.message)

        # 4. Fetch history
        recent_history = await self._fetch_history(conversation_id)

        # 5. Rewrite query
        standalone_query = await self._rewrite_query(recent_history, req.message)

        # 6. Retrieve context
        context = await self._retrieve_context(standalone_query, recent_history)

        # 7. Generate answer using pipeline
        llm = LiteLLMGenerator(model_name=settings.LLM_MODEL, temperature=settings.LLM_TEMPERATURE, request_id=request_id)
        context_formatter = ContextFormatter(max_context_tokens=int(getattr(settings, "LLM_MAX_TOKENS", 4000)))
        prompt_builder = PromptBuilder()
        pipeline = GenerationPipeline(
            llm=llm, context_formatter=context_formatter, prompt_builder=prompt_builder
        )

        history_dicts = [{"role": m.role, "content": m.content} for m in recent_history]
        result = await pipeline.generate_answer(
            req.message, context.results, conversation_history=history_dicts,
            user_tenant_id=self.current_user.tenant_id,
        )

        # 8. Save interaction to DB
        try:
            user_msg = MessageModel(conversation_id=conversation_id, role="user", content=req.message)
            assistant_msg = MessageModel(
                conversation_id=conversation_id, role="assistant", content=result.answer
            )
            self.db.add_all([user_msg, assistant_msg])
            await self.db.commit()
        except Exception as e:
            raise DatabaseError(message="Failed to save conversation messages", operation="commit", details={"error": str(e)})

        return result

    async def generate_streaming(self, conversation_id: uuid.UUID, req: ChatRequest) -> StreamingResponse:
        """Streaming RAG pipeline: retrieve + stream + metadata event."""
        # 1. Verify conversation ownership and tenant isolation
        conversation = await self._verify_conversation(conversation_id)

        # 2. Validate input - Security guardrails
        if not req.message or not req.message.strip():
            raise EmptyQueryError()

        if len(req.message) > settings.MAX_MESSAGE_LENGTH:
            raise ValidationError(
                message=f"Message exceeds maximum length of {settings.MAX_MESSAGE_LENGTH} characters",
                field="message",
                details={"max_length": settings.MAX_MESSAGE_LENGTH, "actual_length": len(req.message)},
            )

        try:
            InputValidator().validate(req.message)
        except SecurityViolationError:
            raise
        except Exception as e:
            raise SecurityViolationError(message=str(e), violation_type="validation")

        # 3. If conversation title is still the default, update it based on the user's message
        if conversation.title == "New Chat":
            conversation.title = self._generate_title(req.message)

        # 4. Fetch history (ownership already verified)
        recent_history = await self._fetch_history(conversation_id)

        # 5. Rewrite query
        standalone_query = await self._rewrite_query(recent_history, req.message)

        # 6. Retrieve context
        context = await self._retrieve_context(standalone_query, recent_history)

        # 7. Prepare streaming generation - stream text deltas + final metadata event
        # Key: NO second LLM call for citations - use already-retrieved context
        llm = LiteLLMGenerator(model_name=settings.LLM_MODEL, temperature=settings.LLM_TEMPERATURE)
        context_formatter = ContextFormatter(max_context_tokens=int(getattr(settings, "LLM_MAX_TOKENS", 4000)))
        prompt_builder = PromptBuilder()

        # Build the system prompt and messages
        formatted_context = context_formatter.build_context_string(context.results)
        system_prompt = prompt_builder.build_system_prompt(formatted_context)

        # Build the prompt using the prompt builder
        chat_messages = prompt_builder.build_prompt(
            query=req.message,
            context_string=formatted_context,
            conversation_history=[{"role": m.role, "content": m.content} for m in recent_history],
        )
        system_prompt = chat_messages.system
        messages_for_llm = chat_messages.messages

        # Define the async generator for the streaming response
        async def generate_stream():
            accumulated_text = ""
            try:
                # 1. Stream text deltas
                for delta in llm.generate_text_stream(
                    system_prompt=system_prompt, messages=messages_for_llm
                ):
                    delta_str = str(delta)
                    accumulated_text += delta_str
                    yield f"data: {json.dumps({'type': 'text', 'delta': delta_str})}\n\n"

                # 2. After stream ends, construct metadata from ALREADY-RETRIEVED context
                # NO SECOND LLM CALL - citations come from the already-fetched context
                citations_data = []
                for i, chunk in enumerate(context.results, 1):
                    chunk_id = getattr(chunk, "chunk_id", None)
                    if chunk_id is None:
                        chunk_id = f"chunk_{i}"
                    source_name = getattr(chunk, "source_name", f"Document {i}")
                    citation = {
                        "chunk_id": str(chunk_id),
                        "source_name": source_name,
                        "quote": None,
                    }
                    citations_data.append(citation)

                # Determine insufficient_information based on context presence
                has_context = len(context.results) > 0 and formatted_context.strip()
                insufficient = not has_context or len(context.results) == 0

                # Yield metadata event with citations and insufficient_info
                metadata_event = json.dumps(
                    {
                        "type": "metadata",
                        "citations": citations_data,
                        "insufficient_information": insufficient,
                    }
                )
                yield f"data: {metadata_event}\n\n"

                # 3. Persist interaction to DB so conversation history is preserved
                try:
                    user_msg = MessageModel(conversation_id=conversation_id, role="user", content=req.message)
                    assistant_msg = MessageModel(
                        conversation_id=conversation_id, role="assistant", content=accumulated_text
                    )
                    self.db.add_all([user_msg, assistant_msg])
                    await self.db.commit()
                except Exception as db_err:
                    logger.warning("failed_to_persist_streamed_message", error=str(db_err))

                # Signal done
                yield f"data: {json.dumps({'type': 'done'})}\n\n"
            except Exception as e:
                # Yield error event
                yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"
                # Signal done
                yield f"data: {json.dumps({'type': 'done'})}\n\n"

        return StreamingResponse(generate_stream(), media_type="text/event-stream")
