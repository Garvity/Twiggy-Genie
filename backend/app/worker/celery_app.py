"""Celery application for background order tracking.

The broker is a Redis-compatible URL (``CELERY_BROKER_URL``), e.g. Upstash Redis over
TLS (``rediss://...``) or Render Key Value. When the URL is empty, Celery stays inert and
the existing lazy simulation on read (``advance_order_if_needed``) continues to work —
so the app never depends on a broker being available.

Worker:   celery -A app.worker.celery_app worker --loglevel=info --concurrency=2
Beat:     celery -A app.worker.celery_app beat --loglevel=info
"""

from __future__ import annotations

from celery import Celery

from app.core.config import settings


def _with_ssl_cert_reqs(url: str) -> str:
    """Celery requires an explicit `ssl_cert_reqs` for `rediss://` (TLS) URLs.

    Default to certificate verification (CERT_REQUIRED) unless the caller already
    specified one, so managed Redis providers such as Upstash work out of the box.
    """
    if not url or not url.startswith("rediss://"):
        return url
    if "ssl_cert_reqs" in url:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}ssl_cert_reqs=CERT_REQUIRED"


_broker_url = _with_ssl_cert_reqs(settings.celery_broker_url)
_result_backend = _with_ssl_cert_reqs(
    settings.celery_result_backend or settings.celery_broker_url
)

celery_app = Celery(
    "twiggy",
    broker=_broker_url or "memory://",
    backend=_result_backend or None,
    include=["app.worker.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    # Retry-safe defaults: at-least-once delivery (tasks are idempotent) and one
    # prefetched task per worker process so long sweeps do not starve.
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    worker_hijack_root_logger=False,
    broker_connection_retry_on_startup=True,
    task_default_queue="orders",
    task_time_limit=60,
    task_soft_time_limit=45,
    # Redis broker visibility timeout: keep short so a crashed worker's task is
    # redelivered promptly instead of waiting an hour.
    broker_transport_options={"visibility_timeout": 300},
    result_backend_transport_options={"visibility_timeout": 300},
)

if settings.celery_active:
    celery_app.conf.beat_schedule = {
        "sweep-active-orders": {
            "task": "app.worker.tasks.sweep_active_orders",
            "schedule": float(settings.order_tracking_interval_seconds),
        },
    }
