# Runbook: RAG Enterprise Knowledge Assistant

## Overview
This runbook documents common failure modes, diagnosis commands, remediation, recovery, and escalation steps for the RAG Enterprise Knowledge Assistant.

## Table of Contents
1. [Worker Failure and Recovery](#worker-failure-and-recovery)
2. [Graceful Shutdown and Retry Behavior](#graceful-shutdown-and-retry-behavior)
3. [Backup and Restore](#backup-and-restore)
4. [Usage and Cost Tracking](#usage-and-cost-tracking)
5. [Common Failure Modes](#common-failure-modes)
6. [Escalation](#escalation)

---

## Worker Failure and Recovery

### Celery Worker Retry Policy
- **Transient errors**: Exponential backoff with jitter
  - Attempt 1: 60s delay
  - Attempt 2: 120s delay (60 * 2)
  - Attempt 3: 180s delay (60 * 3), max 300s with jitter
- **Permanent errors**: Task fails after `max_retries=3`; document status marked as `'failed'`
- **Dead-letter queue**: Failed tasks published to `document_processing_failed` queue for inspection

### Identifying a Worker Failure
1. Check Celery worker logs for `celery_task_failed` events
2. Check the `document_processing_failed` queue for stalled tasks:
   ```bash
   # List messages in the failed queue
   celery -A app.core.celery_app inspect active
   celery -A app.core.celery_app inspect scheduled
   ```
3. Check the document status in PostgreSQL:
   ```sql
   SELECT id, status, error_message, processing_completed_at
   FROM document_model
   WHERE status = 'failed';
   ```

### Recovering from a Worker Failure
1. **For retryable failures**: The task will automatically retry based on the exponential backoff policy. No manual intervention needed.
2. **For permanent failures**:
   - Fix the underlying issue (e.g., fix the document file, update credentials, etc.)
   - Manually retry the task:
     ```bash
     celery -A app.core.celery_app call app.tasks.document_tasks.process_document_task \
       --args='<document_id> <tenant_id> <file_path> <filename>'
     ```
   - Or upload the document again via the API
3. **Inspect the dead-letter queue**:
   ```bash
   # Check DLQ messages
   redis-cli LRANGE document_processing_failed 0 -1
   ```

### Graceful Shutdown
- Workers honor `SIGTERM` signal
- `task_acks_late=True` ensures tasks are not lost on shutdown
- `task_soft_time_limit=270s` and `task_time_limit=300s` prevent runaway tasks
- On shutdown, pending tasks complete before worker exits

---

## Graceful Shutdown and Retry Behavior

### Verifying Graceful Shutdown
1. Send SIGTERM to the Celery worker
2. Observe that in-progress tasks complete before the worker exits
3. Check that no tasks are abandoned (document status stays `processing` or completes properly)

### Retry Behavior Verification
1. **Transient error** (e.g., temporary embedding failure):
   - Task retries with backoff: 60s -> 120s -> 180s
   - After 3 attempts, if still failing, document marked as `'failed'`
   - Error message sanitized and stored in document record

2. **Permanent error** (e.g., invalid document format):
   - Task does not retry (caught by input validation)
   - Document marked as `'failed'` with descriptive error
   - Error sent to dead-letter queue for inspection

### Monitoring Retries
- Check Celery task metrics:
  ```bash
  # Number of retries per task
  celery -A app.core.celery_app stats
  ```
- Check the `document_processing_failed` queue length:
  ```bash
  redis-cli LLEN document_processing_failed
  ```

---

## Backup and Restore

### Backup Procedure
1. **PostgreSQL database**:
   ```bash
   pg_dump -h localhost -U postgres -Fc rag_knowledge_db > backup/rag_knowledge_db.tar
   ```
   - Run daily or as per SLA
   - Verify backup integrity: `pg_restore --dry-run backup/rag_knowledge_db.tar`

2. **Object Storage (MinIO/S3)** - rag-documents bucket:
   ```bash
   # Using mc (MinIO Client)
   mc cp minio/rag-documents/ backup/minio/rag-documents/ --recursive
   ```
   - Or use `aws s3 sync` for S3-compatible storage

3. **Redis (broker and result backend)**:
   ```bash
   redis-cli SAVE  # Creates a dump.rdb file
   ```
   - Or use `redis-bgsave` for non-blocking snapshot

4. **Configuration (.env and pyproject.toml)**:
   - Backup the `.env` file and `pyproject.toml`
   - These contain database credentials, API keys, and settings

### Restore Procedure
1. **PostgreSQL restore**:
   ```bash
   pg_restore -h localhost -U postgres -d rag_knowledge_db backup/rag_knowledge_db.tar
   ```
   - Verify: `psql -d rag_knowledge_db -c "SELECT count(*) FROM document_model;"`

2. **MinIO/S3 restore**:
   ```bash
   mc mb minio/rag-documents-backup
   mc cp backup/minio/rag-documents/* minio/rag-documents-backup/ --recursive
   ```

3. **Redis restore**:
   ```bash
   redis-cli FLUSHALL
   redis-cli RESTORE <ip> <port> dump.rdb
   ```

4. **Configuration restore**:
   - Copy `.env` and `pyproject.toml` back to their locations
   - Restart the application

### Restore Verification
**Important**: A backup procedure alone is not proof that restoration works. After restoring:
1. Verify document count matches: `SELECT count(*) FROM document_model;`
2. Verify a sample of documents have correct status and metadata
3. Test a document upload and processing cycle end-to-end
4. Check that embeddings are retrievable via search queries

---

## Usage and Cost Tracking

### Per-Tenant Usage Tracking
The system tracks the following per-tenant metrics:

| Metric | Type | Description |
|--------|------|-------------|
| `rag_tenant_doc_operations_total` | Counter | Number of document operations (upload, process, embed, vector_store) |
| `rag_tenant_estimated_cost_millidols_total` | Counter | Estimated cost in millidollars for LLM operations |

### Estimated Cost Calculation
- **Embedding cost**: Approximately 1 millidollar per 1,000 embedding tokens
- **Formula**: `estimated_cost = max(1, total_embedding_tokens // 1000)`
- **Actual vs Estimate**: The `rag_tenant_estimated_cost_millidols_total` counter tracks **estimates** based on token counts. Actual costs depend on the LLM provider and model used.

### Viewing Tenant Usage
1. **Prometheus queries**:
   ```promql
   # Total documents processed per tenant
   sum by (tenant_id) (rag_tenant_doc_operations_total{operation="process"})
   
   # Estimated cost per tenant
   sum by (tenant_id) (rag_tenant_estimated_cost_millidols_total)
   ```
2. **Redis monitoring** (for task counts and timing):
   ```bash
   redis-cli INFO stats
   ```
3. **Application logs** (structured correlation):
   ```bash
   # View logs for a specific tenant
   journalctl -u <service> | structlog ... request_id ... tenant_id ...
   ```

### Quota Management
- Quotas can be configured per-tenant in the future by extending the `TENANT_DOC_OPERATIONS` counter with quota limits
- Alert on quota exceedance using Prometheus Alertmanager

---

## Common Failure Modes

### 1. Document Processing Failure
- **Symptom**: Document status stays `processing` or becomes `failed` in the UI
- **Diagnosis**:
  1. Check document status in PostgreSQL: `SELECT status FROM document_model WHERE id = '<doc_id>';`
  2. Check Celery worker logs for `celery_task_failed`
  3. Check dead-letter queue: `redis-cli LLEN document_processing_failed`
- **Remediation**:
  - For transient errors: Wait for automatic retry (exponential backoff)
  - For permanent errors: Re-upload the document or fix the document file
  - Inspect DLQ: `redis-cli LRANGE document_processing_failed 0 -1`

### 2. Worker Timeout
- **Symptom**: Worker process disappears or `task_time_limit` exceeded
- **Diagnosis**:
  1. Check worker logs for `Task expired`
  2. Check task runtime: compare `start_time` vs `processing_completed_at`
  3. Increase `task_time_limit` if consistently exceeded
- **Remediation**:
  - Split large documents into smaller chunks
  - Optimify embedding model or reduce batch size
  - Add more worker concurrency

### 3. Redis Connection Failure
- **Symptom**: `Error 10061 connecting to localhost:6379` in health checks
- **Diagnosis**:
  1. `redis-cli ping`
  2. `redis-cli INFO server`
  3. Check Redis process: `systemctl status redis-server`
- **Remediation**:
  - Restart Redis: `systemctl restart redis-server`
  - Check Redis configuration and memory limits
  - Add Redis as a dependency in the readiness check

### 4. PostgreSQL Connection Failure
- **Symptom**: `could not connect to host` errors in logs
- **Diagnosis**:
  1. `pg_isready`
  2. `systemctl status postgresql`
  3. Check database connection string in `.env`
- **Remediation**:
  - Restart PostgreSQL: `systemctl restart postgresql`
  - Verify database credentials and network accessibility

### 5. Embedding Model Failure
- **Symptom**: `RAG_EMBEDDING_FAILED` errors, no search results
- **Diagnosis**:
  1. Check `litellm` exceptions in logs
  2. Verify API keys and model availability
  2. Test embedding directly: `python -c "from app.rag.embedder.factory import EmbedderFactory; e = await EmbedderFactory.get_embedder(); embeddings = await e.embed_batch(['test'])"`
- **Remediation**:
  - Check `OPENAI_API_KEY` and model availability
  - Add model to allowed models list if new
  - Contact LLM provider for quota increases

---

## Escalation

### When to Escalate
1. **Database corruption**: pg_dump/restore does not fix corrupted data
2. **Persistent DLQ messages**: >10 failed tasks in `document_processing_failed` queue without resolution
3. **LLM provider outage**: Confirmed outage from provider status page
4. **Resource exhaustion**: CPU/memory consistently at 90%+ on workers
5. **Security incident**: Suspected leaked secrets, API key compromise

### Escalation Path
1. **Level 1**: On-call engineer (this runbook, diagnostic commands)
2. **Level 2**: Platform team (Redis/PostgreSSL administration, infrastructure)
3. **Level 3**: LLM provider account team (API key issues, quota increases)
4. **Level 4**: Architecture team (system redesign, capacity planning)

### Contact Information
- On-call: `#platform` on Slack
- LLM Provider: [Provider-specific contact]
- Database Admin: `#db` on Slack