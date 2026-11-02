# ADR-005: Server-Sent Events (SSE) for Streaming Responses

**Status:** Implemented  
**Date:** 2026-10-15

## Context

Users expect real-time streaming of LLM responses — they want to see tokens appear as they are generated, not wait for the entire response. Options considered:

- **WebSocket:** Full-duplex protocol, requires separate connection management
- **HTTP Long Polling:** Complex implementation, multiple HTTP overhead
- **Server-Sent Events (SSE):** HTTP-based, browser-native `EventSource` API, unidirectional streaming

## Decision

Use SSE for streaming LLM responses via the `/conversations/{id}/messages/stream` endpoint.

## Implementation

- `backend/app/services/chat_service.py` — `generate_streaming()` method (async generator emitting SSE events)
- `backend/app/api/v1/endpoints/chat.py` — `/stream` route returning `StreamingResponse`
- `frontend/src/pages/Chat.tsx` — SSE consumer with incremental token display

## SSE Event Types

- `text` — Incremental token delta
- `metadata` — Final citations and insufficient_information flag
- `error` — Error message during generation
- `done` — Stream completion signal

## Trade-offs

| Pros | Cons |
|------|------|
| Browser-native support via `EventSource` (no external libraries) | No cancellation mechanism built into SSE — requires `AbortController` on `fetch` |
| HTTP-based — works through standard proxies without WebSocket upgrade | Limited to server-to-client streaming (cannot send messages back during stream) |
| Automatic reconnection handled by browser | |
| Simpler than WebSocket for unidirectional server-to-client streaming | |

## Consequences

The frontend uses `fetch` with `ReadableStream` to consume SSE data, enabling stop/cancel via `AbortController`. This provides the best UX for real-time response rendering.