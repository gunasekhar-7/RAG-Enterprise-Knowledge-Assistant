import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from fastapi.responses import StreamingResponse

from app.api.v1.endpoints.chat import ChatRequest, send_message_stream
from app.models.user import UserResponse
from app.services.chat_service import ChatService


@pytest.mark.asyncio
async def test_send_message_stream_endpoint():
    """Verify that send_message_stream executes and returns an SSE streaming response."""
    conv_id = uuid4()
    req = ChatRequest(message="What is the company vacation policy?")
    user = UserResponse(
        id=uuid4(),
        email="employee@example.com",
        full_name="Test Employee",
        role="Employee",
        tenant_id=uuid4(),
        is_active=True,
    )
    mock_db = AsyncMock()
    mock_request = MagicMock()
    mock_request.app.state.reranker = MagicMock()

    async def mock_events():
        yield "data: {\"type\": \"text\", \"delta\": \"According to policy\"}\n\n"
        yield "data: {\"type\": \"metadata\", \"citations\": [{\"chunk_id\": \"chunk_1\", \"source_name\": \"Handbook.pdf\"}], \"insufficient_information\": false}\n\n"
        yield "data: {\"type\": \"done\"}\n\n"

    with patch.object(ChatService, "generate_streaming", new_callable=AsyncMock) as mock_stream:
        mock_stream.return_value = StreamingResponse(mock_events(), media_type="text/event-stream")

        response = await send_message_stream(
            conversation_id=conv_id,
            req=req,
            request=mock_request,
            current_user=user,
            tenant_filters={"tenant_id": str(user.tenant_id)},
            db=mock_db,
            _=None,
        )

        assert isinstance(response, StreamingResponse)
        assert response.media_type == "text/event-stream"

        body_chunks = [chunk async for chunk in response.body_iterator]
        body_text = "".join(body_chunks)
        assert "According to policy" in body_text
        assert "Handbook.pdf" in body_text
        assert "\"type\": \"done\"" in body_text


@pytest.mark.asyncio
async def test_send_message_stream_empty_query_rejected():
    """Verify that empty message raises EmptyQueryError or ValidationError."""
    from app.core.exceptions import EmptyQueryError
    conv_id = uuid4()
    req = ChatRequest(message="   ")
    user = UserResponse(
        id=uuid4(),
        email="employee@example.com",
        full_name="Test Employee",
        role="Employee",
        tenant_id=uuid4(),
        is_active=True,
    )
    mock_db = AsyncMock()
    mock_request = MagicMock()
    mock_request.app.state.reranker = MagicMock()

    service = ChatService(db=mock_db, current_user=user, tenant_filters={})
    with patch.object(service, "_verify_conversation", new_callable=AsyncMock):
        with pytest.raises(EmptyQueryError):
            await service.generate_streaming(conv_id, req)

