import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from app.api.v1.endpoints.chat import ChatRequest, router, send_message
from app.models.user import UserResponse
from app.rag.generator.base import Citation, GenerationResult
from app.services.chat_service import ChatService


def test_send_message_endpoint_exists():
    """Test that the original endpoint still exists."""
    routes = [route.path for route in router.routes]
    assert "/conversations/{conversation_id}/messages" in routes

    message_route = [route for route in router.routes if route.path == "/conversations/{conversation_id}/messages"][0]
    assert "POST" in [method for method in message_route.methods]


@pytest.mark.asyncio
async def test_send_message_execution():
    """Test that send_message delegates to ChatService and returns GenerationResult."""
    conv_id = uuid4()
    req = ChatRequest(message="What is the remote work policy?")
    user = UserResponse(
        id=uuid4(),
        email="emp@example.com",
        full_name="Emp",
        role="Employee",
        tenant_id=uuid4(),
        is_active=True,
    )
    mock_db = AsyncMock()
    mock_req = MagicMock()
    mock_req.app.state.reranker = MagicMock()

    expected = GenerationResult(
        answer="Remote work is permitted 2 days per week.",
        citations=[Citation(chunk_id="chunk_1", source_name="policy.pdf", quote="2 days per week")],
        insufficient_information=False,
    )

    with patch.object(ChatService, "generate_answer", new_callable=AsyncMock) as mock_gen:
        mock_gen.return_value = expected
        result = await send_message(
            conversation_id=conv_id,
            req=req,
            request=mock_req,
            current_user=user,
            tenant_filters={"tenant_id": str(user.tenant_id)},
            db=mock_db,
            _=None,
        )
        assert result.answer == expected.answer
        assert len(result.citations) == 1
        assert result.citations[0].source_name == "policy.pdf"

