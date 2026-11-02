#!/usr/bin/env python
"""
Demo script to upload a sample document and test the RAG pipeline.

This script:
1. Logs in as a manager user
2. Uploads a sample document (HR_Policy_2026.md)
3. Waits for async processing to complete
4. Asks a question about the document content
5. Verifies the answer includes citations

Run with: python backend/scripts/demo_upload.py
"""
import asyncio
import httpx
import structlog
from pathlib import Path

logger = structlog.get_logger(__name__)

BASE_URL = "http://localhost:8000/api/v1"
DEMO_USER = "manager@example.com"
DEMO_PASS = "password123"
SAMPLE_DOC = Path(__file__).parent.parent.parent / "data" / "sample_documents" / "HR_Policy_2026.md"


async def login(client: httpx.AsyncClient) -> str:
    """Login and return access token."""
    logger.info("Logging in", user=DEMO_USER)
    response = await client.post(
        f"{BASE_URL}/auth/login",
        data={"username": DEMO_USER, "password": DEMO_PASS},
    )
    response.raise_for_status()
    data = response.json()
    logger.info("Login successful")
    return data["access_token"]


async def upload_document(client: httpx.AsyncClient, token: str) -> dict:
    """Upload a sample document."""
    logger.info("Uploading document", file=SAMPLE_DOC.name)
    
    with open(SAMPLE_DOC, "rb") as f:
        files = {"file": (SAMPLE_DOC.name, f, "text/markdown")}
        headers = {"Authorization": f"Bearer {token}"}
        
        response = await client.post(
            f"{BASE_URL}/documents/upload",
            files=files,
            headers=headers,
            timeout=30.0,
        )
    
    response.raise_for_status()
    doc_data = response.json()
    logger.info("Document uploaded", document_id=doc_data["document_id"], status=doc_data["status"])
    return doc_data


async def wait_for_processing(client: httpx.AsyncClient, token: str, document_id: str, max_wait: int = 60) -> dict:
    """Wait for document processing to complete."""
    logger.info("Waiting for document processing", document_id=document_id)
    headers = {"Authorization": f"Bearer {token}"}
    
    for i in range(max_wait):
        response = await client.get(
            f"{BASE_URL}/documents/{document_id}",
            headers=headers,
        )
        response.raise_for_status()
        doc_data = response.json()
        
        if doc_data["status"] == "completed":
            logger.info("Document processing completed", document_id=document_id)
            return doc_data
        elif doc_data["status"] == "failed":
            raise RuntimeError(f"Document processing failed for {document_id}")
        
        logger.info("Document still processing", status=doc_data["status"], attempt=i+1)
        await asyncio.sleep(1)
    
    raise TimeoutError(f"Document processing did not complete within {max_wait} seconds")


async def ask_question(client: httpx.AsyncClient, token: str, question: str) -> dict:
    """Ask a question to the RAG system."""
    logger.info("Asking question", question=question)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    
    # First create a conversation
    conv_response = await client.post(
        f"{BASE_URL}/chat/conversations",
        headers=headers,
        json={"title": "Demo Conversation"},
    )
    conv_response.raise_for_status()
    conv_data = conv_response.json()
    conversation_id = conv_data["conversation_id"]
    logger.info("Created conversation", conversation_id=conversation_id)
    
    # Send message
    msg_response = await client.post(
        f"{BASE_URL}/chat/conversations/{conversation_id}/messages",
        headers=headers,
        json={"message": question},
    )
    msg_response.raise_for_status()
    msg_data = msg_response.json()
    logger.info("Received answer", has_citations=len(msg_data.get("citations", [])) > 0)
    return msg_data


async def main():
    """Run the demo workflow."""
    logger.info("Starting RAG Enterprise Knowledge Assistant Demo")
    
    # Check if sample document exists
    if not SAMPLE_DOC.exists():
        logger.error("Sample document not found", path=str(SAMPLE_DOC))
        return 1
    
    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            # 1. Login
            token = await login(client)
            
            # 2. Upload document
            doc_data = await upload_document(client, token)
            
            # 3. Wait for processing
            doc_data = await wait_for_processing(client, token, doc_data["document_id"])
            
            # 4. Ask a question
            question = "What is the policy for carrying over unused vacation days?"
            answer_data = await ask_question(client, token, question)
            
            # 5. Verify answer
            answer = answer_data.get("answer", "")
            citations = answer_data.get("citations", [])
            insufficient = answer_data.get("insufficient_information", True)
            
            print("\n" + "="*60)
            print("DEMO RESULT")
            print("="*60)
            print(f"Question: {question}")
            print(f"Answer: {answer}")
            print(f"Insufficient Information: {insufficient}")
            print(f"Citations: {len(citations)}")
            
            for i, citation in enumerate(citations, 1):
                print(f"  Citation {i}: {citation.get('source', 'unknown')} (chunk: {citation.get('chunk_id', 'unknown')})")
            
            # Verify
            if "5 unused vacation days" in answer or "5 days" in answer:
                print("\n✅ SUCCESS: Answer contains expected content about 5 vacation days")
            else:
                print("\n⚠️  WARNING: Answer may not contain expected content")
            
            if citations:
                print("✅ SUCCESS: Answer includes source citations")
            else:
                print("❌ FAILURE: Answer missing citations")
            
            if not insufficient:
                print("✅ SUCCESS: System found sufficient information")
            else:
                print("❌ FAILURE: System reported insufficient information")
            
            print("="*60)
            
            return 0
            
        except httpx.HTTPStatusError as e:
            logger.error("HTTP error", status=e.response.status_code, body=e.response.text)
            return 1
        except Exception as e:
            logger.error("Demo failed", error=str(e))
            return 1


if __name__ == "__main__":
    exit(asyncio.run(main()))