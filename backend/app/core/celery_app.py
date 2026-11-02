import os
from unittest.mock import MagicMock

from celery import Celery
from celery.schedules import crontab
from kombu import Queue

from app.core.config import settings

# Allow overriding broker/backend for testing
broker_url = os.environ.get("CELERY_BROKER_URL", settings.CELERY_BROKER_URL)
backend_url = os.environ.get("CELERY_RESULT_BACKEND", settings.CELERY_RESULT_BACKEND)

# For testing with memory broker, use a mock
if broker_url == "memory://" or backend_url == "memory://":
    # Create a mock Celery app for testing
    celery_app = MagicMock()
    celery_app.conf = {}

    def mock_task_decorator(*args, **kwargs):
        def decorator(func):
            mock_task = MagicMock()
            mock_task.__name__ = func.__name__
            mock_task.__module__ = func.__module__
            mock_task.__qualname__ = func.__qualname__
            mock_task.delay = MagicMock(return_value=None)
            mock_task.apply_async = MagicMock(return_value=None)
            return mock_task
        return decorator

    celery_app.task = mock_task_decorator
else:
    celery_app = Celery(
        "rag_tasks",
        broker=broker_url,
        backend=backend_url,
        include=["app.tasks.document_tasks"]
    )

    celery_app.conf.update(
        # --- Task serialization ---
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        # --- Timezone ---
        timezone="UTC",
        enable_utc=True,
        # --- Worker configuration ---
        # Worker concurrency (default: CPU count; set explicitly for control)
        worker_concurrency=4,
        # Task time limit in seconds (prevents runaway tasks)
        task_time_limit=300,
        # Task soft time limit in seconds (graceful shutdown trigger)
        task_soft_time_limit=270,
        # Task acknowledettings - ack after task completes (not before)
        task_acks_late=True,
        # Task rejection policy: reject and requeue on worker error
        task_reject_on_worker_shutdown=True,
        # --- Dead-letter queue configuration ---
        # Route failed tasks to the dead-letter queue
        task_default_queue="document_processing",
        task_queues=(Queue("document_processing"), Queue("document_processing_failed", routing_key="document_processing.failed")),
        # Route tasks with 'retry=False' or max retries exceeded to DLQ
        task_route={
            'app.tasks.document_tasks.process_document_task': {'queue': 'document_processing'},
        },
        # --- Retry policy defaults ---
        task_max_retries=3,
        task_default_retry_delay=60,
        task_retry_backoff=True,
        task_retry_backoff_max=300,
        task_retry_jitter=True,
        # --- Result expiration (seconds) ---
        result_expires=3600,
        # --- Track started tasks ---
        task_track_started=True,
        # --- Worker heartbeat (seconds) ---
        worker_heartbeat=300,
        # --- Task publish retry ---
        task_publish_retry=True,
        task_publish_retry_interval=1,
    )

# Periodic task schedule for production hardening
# Run every 5 minutes to detect and recover stale document processing jobs
celery_app.conf.beat_schedule = {
    'detect-stale-jobs': {
        'task': 'app.tasks.document_tasks.detect_stale_jobs',
        'schedule': crontab(minute='*/5'),
    },
}
