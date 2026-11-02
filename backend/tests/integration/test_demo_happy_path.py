"""
Demo Happy-Path Integration Test

This test verifies the complete RAG pipeline with real components:
1. Login as manager
2. Upload a real document (HR_Policy_2026.md)
3. Wait for async processing
4. Query the document
4. Verify answer contains expected content and citations

Uses LocalEmbedder (sentence-transformers) to avoid external API dependencies.
The LLM generation is tested with the real LiteLLMGenerator which requires
an OPENAI_API_KEY in .env. If not available, the test is skipped.
"""
import os
import uuid
from pathlib import Path

import pytest
import httpx

from app.core.config import settings
from app.core.security import get_password_hash
from app.db.session import AsyncSessionLocal
from app.models.db import UserModel, DocumentModel
from app.models.user import Role


# Demo configuration
DEMO_USER_EMAIL = "manager@example.com"
DEMO_USER_PASS = "password123"
DEMO_TENANT_ID = None  # Will be set from seeded user
SAMPLE_DOC_PATH = Path(__file__).parent.parent.parent / "data" / "sample_documents" / "HR_Policy_2026.md"

# Skip if no API key (test requires real LLM for generation)
REQUIRES_API_KEY = bool(os.getenv("OPENAI_API_KEY") and os.getenv("OPENAI_API_KEY") != "sk-proj-mock-api-key-replace-with-your-real-key")


@pytest.mark.skipif(not REQUIRES_API_KEY, reason="Requires valid OPENAI_API_KEY in .env")
@pytest.mark.asyncio
async def test_demo_happy_path():
    """
    Full end-to-end demo test verifying:
    - Document upload and processing
    - Embedding and storage
    - Retrieval and generation
    - Citation inclusion
    """
    async with httpx.AsyncClient(base_url="http://localhost:8000/api/v1", timeout=120.0) as client:
        # --- Step 1: Login ---
        login_resp = await client.post(
            "/auth/login",
            data={"username": DEMO_USER_EMAIL, "password": DEMO_USER_PASS},
        )
        assert login_resp.status_code == 200, f"Login failed: {login_resp.text}"
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        # --- Step 2: Upload Document ---
        assert SAMPLE_DOC_PATH.exists(), f"Sample doc not found: {SAMPLE_DOC_PATH}"
        
        with open(SAMPLE_DOC_PATH, "rb") as f:
            files = {"file": (SAMPLE_DOC_PATH.name, f, "text/markdown")}
            upload_resp = await client.post("/documents/upload", files=files, headers=headers)
        
        assert upload_resp.status_code == 202, f"Upload failed: {upload_resp.text}"
        doc_data = upload_resp.json()
        document_id = doc_data["document_id"]
        assert doc_data["status"] == "processing"
        
        # --- Step 3: Wait for Processing ---
        for attempt in range(60):
            status_resp = await client.get(f"/documents/{document_id}", headers=headers)
            assert status_resp.status_code == 200
            status_data = status_resp.json()
            
            if status_data["status"] == "completed":
                break
            elif status_data["status"] == "failed":
                pytest.fail(f"Document processing failed: {status_data}")
            await asyncio.sleep(1)
        else:
            pytest.fail(f"Document processing timeout after 60s. Last status: {status_data['status']}")
        
        # --- Step 4: Create Conversation ---
        conv_resp = await client.post(
            "/chat/conversations",
            headers=headers,
            json={"title": "Demo Test Conversation"},
        )
        assert conv_resp.status_code == 201
        conversation_id = conv_resp.json()["conversation_id"]
        
        # --- Step 5: Ask Question ---
        question = "What is the policy for carrying over unused vacation days?"
        msg_resp = await client.post(
            f"/chat/conversations/{conversation_id}/messages",
            headers=headers,
            json={"message": question},
        )
        assert msg_resp.status_code == 200, f"Message failed: {msg_resp.text}"
        answer_data = msg_resp.json()
        
        # --- Step 6: Verify Answer ---
        answer = answer_data.get("answer", "")
        citations = answer_data.get("citations", [])
        insufficient = answer_data.get("insufficient_information", True)
        
        # Verify answer is not empty
        assert answer, "Answer should not be empty"
        
        # Verify answer contains expected content
        expected_phrases = ["5", "vacation", "carry", "March"]
        found_phrases = sum(1 for phrase in expected_phrases if phrase.lower() in answer.lower())
        assert found_phrases >= 2, f"Answer missing expected content. Got: {answer}"
        
        # Verify citations are present
        assert citations, "Answer must include citations"
        assert len(citations) >= 1, "At least one citation required"
        
        # Verify citation structure
        for citation in citations:
            assert "source" in citation, "Citation must have source"
            assert "chunk_id" in citation, "Citation must have chunk_id"
            assert "text" in citation, "Citation must have text snippet"
        
        # Verify sufficient information found
        assert not insufficient, "System should find sufficient information for this query"
        
        print(f"\n✅ Demo test passed!")
        print(f"Question: {question}")
        print(f"Answer: {answer[:200]}...")
        print(f"Citations: {len(citations)}")
        for c in citations:
            print(f"  - {c['source']} (chunk: {c['chunk_id']})")


@pytest.mark.skipif(not REQUIRES_API_KEY, reason="Requires valid OPENAI_API_KEY in .env")
@pytest.mark.asyncio
async def test_demo_negative_query():
    """Test that negative queries return 'Insufficient information'."""
    async with httpx.AsyncClient(base_url="http://localhost:8000/api/v1", timeout=60.0) as client:
        # Login
        login_resp = await client.post(
            "/auth/login",
            data={"username": DEMO_USER_EMAIL, "password": DEMO_USER_PASS},
        )
        token = login_resp.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        # Create conversation
        conv_resp = await client.post(
            "/chat/conversations",
            headers=headers,
            json={"title": "Negative Query Test"},
        )
        conversation_id = conv_resp.json()["conversation_id"]
        
        # Ask negative question
        question = "What is the company policy on employee relocation to Mars?"
        msg_resp = await client.post(
            f"/chat/conversations/{conversation_id}/messages",
            headers=headers,
            json={"message": question},
        )
        assert msg_resp.status_code == 200
        answer_data = msg_resp.json()
        
        # Verify insufficient information
        assert answer_data.get("insufficient_information"), "Should report insufficient information"
        assert "Insufficient information" in answer_data.get("answer", ""), "Answer should mention insufficient info"
        
        # Citations should be empty or minimal
        citations = answer_data.get("citations", [])
        assert len(citations) == 0 or (len(citations) == 1 and citations[0].get("text", "").strip() == "")


if __name__ == "__main__":
    # Allow running directly for manual testing
    import asyncio
    asyncio.run(test_demo_happy_path())