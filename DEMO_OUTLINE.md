# Demo Outline: Two-to-Three-Minute Workflow

## 0:00-0:30 — Sign In
- Open the application at `http://localhost`
- Sign in as an employee (`employee@example.com` / `password123`)
- Observe the Dashboard landing page with navigation to Chat, Documents, Admin

## 0:30-1:00 — Upload a Document
- Navigate to the Documents page
- Click **Upload Document**, select a sample PDF (e.g., HR policy)
- Confirm the upload; the document appears with status **"processing"**
- Explain that the backend is processing the document asynchronously via Celery (no HTTP timeout)

## 1:00-1:30 — Ask a Question
- Go to the Chat page, start a new conversation
- Ask a question about the document: **"What is the vacation policy?"**
- Watch the streaming response: tokens appear incrementally via SSE
- At the end, see source citations with verifiable quotes from the chunk

## 1:30-2:00 — Follow‑up Question
- Ask a follow‑up that uses conversation history: **"How does that compare to the sick‑leave policy?"**
- The answer is contextual, cites the same document, and respects tenant isolation

## 2:00-2:30 — Admin Functionality (if time permits)
- Navigate to the Admin dashboard
- Show tenant/user management overview (read‑only demonstration)

## 2:30-3:00 — Conclusion & Limitations
- Acknowledge that this is a demo; the system has known limitations
- Mention: no document delete route, feedback endpoint not wired, SSE does not persist messages
- Point to the README and docs for full transparency

**Key takeaway:** The system demonstrates end‑to‑end streaming RAG, asynchronous ingestion, and tenant‑isolated chat — all while openly documenting gaps so a reviewer can inspect the code independently.