# API Reference

All endpoints are mounted under `/api/v1` (`backend/app/api/v1/api.py`). Base URL examples assume a
local Docker stack (`http://localhost:8000`).

**Interactive docs:** `http://localhost:8000/docs` (Swagger UI) and `/redoc`. These are **only served
when `ENVIRONMENT=development`** — `backend/app/main.py` disables `docs_url`, `redoc_url`, and
`openapi_url` otherwise.

## Authentication

Most endpoints require a JWT bearer token. Obtain one from `POST /api/v1/auth/login`.

```
POST /api/v1/auth/login
Content-Type: application/x-www-form-urlencoded
```

> The login body is **form-encoded, not JSON** — FastAPI's OAuth2 password flow. A JSON body returns `422`.

**Request:** `username=manager@example.com&password=password123`

**Response `200`:**

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
  "token_type": "bearer",
  "expires_in": 3600
}
```

Send it as a header on subsequent calls:

```
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...
```

**Refresh** (`POST /api/v1/auth/refresh`) rotates the access token; **logout** (`POST /api/v1/auth/logout`)
clears the refresh cookie; `GET /api/v1/auth/me` returns the current user.

## Rate limits

Enforced by `backend/app/api/dependencies/rate_limit_checker.py` via a Redis-backed sliding window.
Per-scope limits are configured in `.env` (defaults shown):

| Scope | User / min | Tenant / min | IP / min |
|---|---|---|---|
| `RATE_LIMIT_CHAT_MESSAGE_*` | 10 | 100 | 50 |
| `RATE_LIMIT_SEARCH_*` | 20 | 300 | 100 |
| `RATE_LIMIT_UPLOAD_*` | 5 | 50 | 20 |
| `RATE_LIMIT_AUTH_*` | — (IP only) | — | 10 |

**Behaviour when a limit is exceeded:**

- Status: **`429 Too Many Requests`** (`backend/app/core/rate_limit_exception.py`)
- Body includes the limit details in `details`.
- Per-user and per-tenant limits are both checked; either can trip.
- Unauthenticated requests fall back to per-IP limiting.
- `RATE_LIMIT_FAIL_MODE=closed` (default) means requests are **blocked** if Redis is unavailable —
  a Redis outage fails closed into `429`/`503`, not into open access.

## Error format

Errors are raised as `HTTPException(..., detail=...)`, so responses are the FastAPI default shape:

```json
{
  "detail": "Conversation not found"
}
```

Observed status codes across the app (`backend/app/core/exceptions.py`):

| Status | Raised by |
|---|---|
| `400` | Empty query, validation error, invalid filters |
| `401` | Missing/invalid/expired token, inactive user |
| `403` | Insufficient role for the operation |
| `404` | Conversation or document not found |
| `409` | Duplicate document (identical SHA-256) |
| `413` | Upload exceeds `MAX_UPLOAD_SIZE` |
| `415` | Unsupported media type |
| `422` | Pydantic validation failure |
| `429` | Rate limit exceeded |
| `502` | Upstream LLM or embedding provider failure |
| `503` | Dependency unavailable |
| `504` | Upstream timeout |

---

## Endpoints

### Auth

| Method | Path | Auth |
|---|---|---|
| `POST` | `/auth/login` | — |
| `POST` | `/auth/refresh` | refresh cookie |
| `POST` | `/auth/logout` | — |
| `GET` | `/auth/me` | bearer |

### Health

| Method | Path | Auth | Notes |
|---|---|---|---|
| `GET` | `/health` | — | App-level health (`response_model=HealthResponse`) |
| `GET` | `/health/live` | — | **Not in `health.py`** — defined directly in `backend/app/main.py` |
| `GET` | `/health/ready` | — | **Not in `health.py`** — checks postgres/redis/reranker |

> Liveness/readiness live in `main.py`, not the `health` router. Store these two paths separately in
> any client collection.

### Chat

| Method | Path | Auth | Notes |
|---|---|---|---|
| `POST` | `/chat/conversations` | bearer | `201`, creates conversation titled "New Chat" |
| `GET` | `/chat/conversations` | bearer | Paginated (`limit`, `offset`) |
| `GET` | `/chat/conversations/{id}` | bearer | Single conversation |
| `PUT` | `/chat/conversations/{id}` | bearer | Rename; body is `{"title": "..."}` |
| `DELETE` | `/chat/conversations/{id}` | bearer | `204` |
| `POST` | `/chat/conversations/{id}/messages` | bearer | **Non-streaming.** Persists both messages |
| `POST` | `/chat/conversations/{id}/messages/stream` | bearer | **SSE stream. Does not persist** — see [Streaming caveat](#streaming-does-not-persist) |

#### Non-streaming message

```bash
curl -X POST 'http://localhost:8000/api/v1/chat/conversations/{id}/messages' \
  -H 'Authorization: Bearer <TOKEN>' \
  -H 'Content-Type: application/json' \
  -d '{"message": "What is the vacation policy?"}'
```

**Response `200`** (`GenerationResult`):

```json
{
  "answer": "Employees may carry forward a maximum of 5 unused vacation days...",
  "citations": [
    {
      "chunk_id": "doc_hr_policy_2026_c0000",
      "source_name": "HR_Policy_2026.md",
      "quote": "Employees may carry forward a maximum of 5 unused vacation days..."
    }
  ],
  "insufficient_information": false,
  "prompt_tokens": 0,
  "completion_tokens": 0,
  "total_tokens": 0
}
```

#### Streaming message

```bash
curl -N -X POST 'http://localhost:8000/api/v1/chat/conversations/{id}/messages/stream' \
  -H 'Authorization: Bearer <TOKEN>' \
  -H 'Content-Type: application/json' \
  -d '{"message": "What is the vacation policy?"}'
```

SSE frames:

```
data: {"type": "text", "delta": "Employees may carry forward a maximum of 5 unused vacation days..."}
data: {"type": "metadata", "citations": [{"chunk_id": "doc_hr_policy_2026_c0000", "source_name": "HR_Policy_2026.md", "quote": null}], "insufficient_information": false}
data: {"type": "done"}
```

On failure the stream emits `{"type": "error", "message": "..."}` before `done`.

#### Streaming caveat

`ChatService.generate_streaming` (`backend/app/services/chat_service.py:196`) **does not write to the
database.** Only `generate_answer` (line 128) persists user and assistant messages. Consequences:

- A conversation whose turns are produced through `/stream` will be **empty** on
  `GET /chat/conversations/{id}` and in `GET /chat/conversations`.
- Re-reading history for query rewriting will not see streamed turns.

The frontend (`frontend/src/pages/Chat.tsx`) posts to the `/stream` path, so in the default UI
conversation history is not retained server-side after a reload.

### Documents

| Method | Path | Auth | Notes |
|---|---|---|---|
| `POST` | `/documents/upload` | Manager+ | **`202`** Accepted — processing is async |
| `GET` | `/documents` | bearer | List for current tenant/user |
| `GET` | `/documents/{id}` | bearer | Single document |
| `GET` | `/documents/{id}/job` | bearer | Poll processing status |
| `POST` | `/documents/{id}/retry` | bearer | Re-enqueue failed processing. **No role check** — any authenticated user may retry, not just Manager+ |

**Upload:**

```bash
curl -X POST 'http://localhost:8000/api/v1/documents/upload' \
  -H 'Authorization: Bearer <TOKEN>' \
  -F 'file=@./HR_Policy_2026.md'
```

**Response `202`:**

```json
{
  "document_id": "a1b2c3d4-e5f6-7890-g1h2-i3j4k5l6m7n8",
  "filename": "HR_Policy_2026.md",
  "status": "processing",
  "created_at": "2026-10-15T04:00:00Z",
  "token_count": 0,
  "sha256_hash": "…"
}
```

Status lifecycle: `queued` → `processing` → `completed` | `failed`. Poll
`GET /documents/{id}/job` until it leaves `processing`.

> **No delete route exists.** `backend/app/api/v1/endpoints/documents.py` defines only upload, list,
> get, job, and retry — yet `frontend/src/pages/Documents.tsx:184` calls
> `DELETE /documents/{id}`. The delete button in the UI returns `405` when clicked. The admin role's
> delete capability described in earlier versions of this README was removed with that route.

### Search

`POST /api/v1/search` — direct hybrid retrieval, **no LLM call**. Returns raw chunks.

```bash
curl -X POST 'http://localhost:8000/api/v1/search' \
  -H 'Authorization: Bearer <TOKEN>' \
  -H 'Content-Type: application/json' \
  -d '{"query": "vacation accrual rate", "top_k": 5}'
```

**Request** (`SearchRequest`): `query` (required), `top_k` (1–50, default 5), `filters` (optional dict).

**Response `200`** (`RankedContext`):

```json
{
  "query": "vacation accrual rate",
  "results": [
    {
      "chunk_id": "doc_hr_policy_2026_c0000",
      "text": "Employees may carry forward a maximum of 5 unused vacation days...",
      "score": 0.91,
      "citation": "HR_Policy_2026.md",
      "metadata": {"tenant_id": "…", "chunk_index": 0}
    }
  ],
  "total_found": 1
}
```

### Admin (Administrator role)

| Method | Path | Notes |
|---|---|---|
| `GET` | `/admin/dashboard` | System statistics |
| `GET` | `/admin/tenants` | List tenants |
| `POST` | `/admin/tenants` | Create tenant |
| `GET` | `/admin/tenants/{id}/users` | List tenant users |
| `POST` | `/admin/tenants/{id}/users` | Create user in tenant |
| `POST` | `/admin/users` | Create user |
| `PUT` | `/admin/users/{id}` | Update user |
| `DELETE` | `/admin/users/{id}` | `204` |
| `GET` | `/admin/feedback` | List feedback |
| `GET` | `/admin/feedback/stats` | Feedback aggregates |
| `DELETE` | `/admin/feedback/{id}` | `204` |

### Metrics

`GET /metrics` — Prometheus text exposition, defined in `backend/app/main.py`. Not under `/api/v1`.

### Endpoint present in code but **not reachable**

`backend/app/api/v1/endpoints/feedback.py` exists but **is not registered** in
`backend/app/api/v1/api.py`. Its routes are therefore not served. Feedback data can still be read
through `/admin/feedback`. Treat the standalone feedback endpoint as unwired.
