import urllib.request

from celery import shared_task
from django.conf import settings

from common import clock
from payments.signature import sign

RETRY_DELAYS = [5, 15, 45, 135, 405]


@shared_task(bind=True, max_retries=len(RETRY_DELAYS))
def deliver_webhook(self, body: str) -> None:
    """Every attempt gets a new timestamp and signature. The body, and so the event_id, stays the same."""
    raw = body.encode()
    timestamp = int(clock.now().timestamp())
    request = urllib.request.Request(
        settings.PAYMENT_WEBHOOK_URL,
        data=raw,
        headers={
            "Content-Type": "application/json",
            "X-Timestamp": str(timestamp),
            "X-Signature": sign(settings.PAYMENT_WEBHOOK_SECRET, timestamp, raw),
        },
    )
    try:
        urllib.request.urlopen(request, timeout=10).close()  # raises on any answer that is not 2xx
    except OSError as error:
        delay = RETRY_DELAYS[min(self.request.retries, len(RETRY_DELAYS) - 1)]
        raise self.retry(exc=error, countdown=delay)
