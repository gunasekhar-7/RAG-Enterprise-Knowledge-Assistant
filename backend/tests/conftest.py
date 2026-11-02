# tests/conftest.py
import asyncio
import uuid
from datetime import datetime, timezone
from typing import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient, ASGITransport

# Set test environment variables before importing app
import os
os.environ["ENVIRONMENT"] = "testing"
os.environ["JWT_SECRET"] = "test-secret-key-for-testing-only-32-chars!!"
os.environ["POSTGRES_HOST"] = "localhost"
os.environ["POSTGRES_PORT"] = "5432"
os.environ["POSTGRES_DB"] = "rag_knowledge_db"
os.environ["POSTGRES_USER"] = "postgres"
os.environ["POSTGRES_PASSWORD"] = "postgres"
os.environ["REDIS_HOST"] = "localhost"
os.environ["REDIS_PORT"] = "6379"
os.environ["OPENAI_API_KEY"] = "sk-test-key"
os.environ["LITELLM_API_KEY"] = "sk-test-key"
os.environ["LITELLM_MODEL"] = "gpt-4o-mini"

from app.main import app
from app.core.config import settings
from app.core.security import ALGORITHM, create_access_token
from app.db.session import get_db_session
from app.models.user import Role
from app.models.db import (
    UserModel, ConversationModel, MessageModel, 
    RefreshTokenModel, DocumentModel
)
from sqlalchemy import select, func


# Mock storage for in-memory testing
MOCK_USERS = {}  # user_id -> {"role": Role, "tenant_id": str}
MOCK_CONVERSATIONS = {}
MOCK_MESSAGES = []  # List of MessageModel objects
MOCK_REFRESH_TOKENS = {}  # jti -> RefreshTokenModel
MOCK_DOCUMENTS = {}  # document_id -> DocumentModel


class MockResult:
    def __init__(self, role, user_exists=True, user_id=None, tenant_id=None):
        self.role = role
        self.user_exists = user_exists
        self.user_id = user_id
        self.tenant_id = tenant_id
        self.rowcount = 0  # Default rowcount for queries that check it

    def _get_mock_user(self):
        import uuid

        from app.models.db import UserModel

        if not self.user_exists:
            return None

        return UserModel(
            id=uuid.UUID(self.user_id) if self.user_id else uuid.uuid4(),
            email="mock@example.com",
            full_name="Mock User",
            role=self.role,
            tenant_id=uuid.UUID(self.tenant_id) if self.tenant_id else uuid.uuid4(),
            is_active=True,
        )

    def _get_mock_conversation(self, conversation_id):
        """Get a mock conversation if it exists."""
        return MOCK_CONVERSATIONS.get(str(conversation_id))

    def scalars(self):
        parent = self

        class MockScalars:
            def all(self):
                return []

            def first(self):
                return parent._get_mock_user()

        return MockScalars()

    def scalar(self):
        """Return a single scalar result."""
        return None

    def scalar_one_or_none(self):
        return self._get_mock_user()

    def all(self):
        return []


class MockDbSession:
    def __init__(self, raise_error=None):
        self.raise_error = raise_error

    def add(self, obj):
        if self.raise_error:
            raise self.raise_error
        import uuid
        from datetime import datetime, timezone

        if not getattr(obj, "id", None):
            obj.id = uuid.uuid4()
        if hasattr(obj, "created_at") and not getattr(obj, "created_at", None):
            obj.created_at = datetime.now(timezone.utc)
        if hasattr(obj, "updated_at") and not getattr(obj, "updated_at", None):
            obj.update_at = datetime.now(timezone.utc)

        # Store conversations in mock storage
        if isinstance(obj, ConversationModel):
            MOCK_CONVERSATIONS[str(obj.id)] = obj
        # Store messages in mock storage
        if isinstance(obj, MessageModel):
            MOCK_MESSAGES.append(obj)
        # Store refresh tokens in mock storage
        if isinstance(obj, RefreshTokenModel):
            MOCK_REFRESH_TOKENS[str(obj.jti)] = obj

    async def execute(self, stmt, *args, **kwargs):
        if self.raise_error:
            raise self.raise_error
        
        stmt_str = str(stmt).lower()
        
        # Handle user queries (for get_current_user) - return first user in MOCK_USERS
        if "user" in stmt_str and "where" in stmt_str:
            # Get first user from MOCK_USERS as fallback
            user = None
            for uid, user_info in MOCK_USERS.items():
                user = UserModel(
                    id=uuid.UUID(uid),
                    email=f"{user_info['role'].value.lower()}@example.com",
                    full_name=f"Mock {user_info['role'].value} User",
                    role=user_info["role"],
                    tenant_id=uuid.UUID(user_info["tenant_id"]),
                    is_active=True,
                    hashed_password="mock_hash",
                )
                break
            
            result = MagicMock()
            result.scalar_one_or_none.return_value = user
            result.rowcount = 1 if user else 0
            result.scalars.return_value.first.return_value = user
            result.scalars.return_value.all.return_value = [user] if user else []
            return result
        
        # Return a MagicMock that acts like a result with rowcount
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        result.rowcount = 5  # Default count for scalar queries
        result.scalars.return_value.all.return_value = []
        return result

    async def scalar(self, stmt, *args, **kwargs):
        """Handle scalar queries like select(func.count(...))."""
        if self.raise_error:
            raise self.raise_error
        
        # For count queries, return a mock count
        stmt_str = str(stmt).lower()
        if "count" in stmt_str or "sum" in stmt_str:
            return 5  # Mock count
        return 0

    def add_all(self, objs):
        for obj in objs:
            self.add(obj)

    async def commit(self):
        if self.raise_error:
            raise self.raise_error

    async def refresh(self, obj):
        pass

    async def delete(self, obj):
        pass

    async def rollback(self):
        pass


import redis.asyncio as redis_async  # noqa: E402

from app.db.session import get_db_session  # noqa: E402


class MockRedis:
    def __init__(self):
        self.data = {}

    async def ping(self):
        return True

    async def aclose(self):
        pass

    async def close(self):
        pass

    async def script_load(self, script):
        return "mock_sha"

    async def evalsha(self, sha, num_keys, key, limit, window_seconds, now):
        if key not in self.data:
            self.data[key] = {"tokens": limit, "last_refill": now}

        bucket = self.data[key]
        time_passed = now - bucket["last_refill"]
        refill_rate = limit / window_seconds
        tokens_to_add = int(time_passed * refill_rate)

        if tokens_to_add > 0:
            bucket["tokens"] = min(limit, bucket["tokens"] + tokens_to_add)

        if bucket["tokens"] >= 1:
            bucket["tokens"] -= 1
            return [bucket["tokens"], now + window_seconds]
        return [-1, now + window_seconds]

    async def incr(self, key):
        if key not in self.data:
            self.data[key] = 0
        self.data[key] += 1
        return self.data[key]

    async def expire(self, key, seconds):
        pass

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, ex=None):
        self.data[key] = value


async def mock_from_url(*args, **kwargs):
    return MockRedis()


# Patch Redis
redis_async.from_url = mock_from_url


import litellm  # noqa: E402


class MockLiteLLMResponse:
    def __init__(self):
        import json

        self.data = [{"embedding": [0.1] * 1536}]
        mock_json_content = json.dumps({"answer": "Mocked LLM Response", "citations": []})
        self.choices = [
            type("Choice", (), {"message": type("Message", (), {"content": mock_json_content})()})
        ]


def mock_embedding(*args, **kwargs):  # noqa: ARG001
    return MockLiteLLMResponse()


async def mock_acompletion(*args, **kwargs):  # noqa: ARG001
    return MockLiteLLMResponse()


litellm.embedding = mock_embedding
litellm.acompletion = mock_acompletion

app.dependency_overrides[get_db_session] = lambda: MockDbSession()

# Initialize app state for reranker to prevent AttributeError in tests
app.state.reranker = MagicMock()


def _get_auth_headers(role) -> dict[str, str]:
    user_id = str(uuid.uuid4())
    tenant_id = str(uuid.uuid4())
    MOCK_USERS[user_id] = {"role": role, "tenant_id": tenant_id}
    token = create_access_token(
        {
            "sub": user_id,
            "email": f"{role.lower()}@example.com",
            "role": role,
            "tenant_id": tenant_id,
        }
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def admin_client() -> AsyncGenerator[AsyncClient, None]:
    headers = _get_auth_headers(Role.ADMINISTRATOR)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as ac:
        yield ac


@pytest.fixture
async def manager_client() -> AsyncGenerator[AsyncClient, None]:
    headers = _get_auth_headers(Role.MANAGER)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as ac:
        yield ac


@pytest.fixture
async def employee_client() -> AsyncGenerator[AsyncClient, None]:
    headers = _get_auth_headers(Role.EMPLOYEE)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as ac:
        yield ac