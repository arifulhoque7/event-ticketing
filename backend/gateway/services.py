import json
import uuid

from django.conf import settings

from gateway.models import Charge
from gateway.tasks import deliver_webhook


def create_charge(ref: str, amount_bdt: int, return_url: str) -> None:
    Charge.objects.create(ref=ref, amount_bdt=amount_bdt, return_url=return_url)


def press_button(charge: Charge, button: str) -> None:
    """The four buttons of the pay page. Each press is one event with one event_id."""
    body = json.dumps(
        {
            "event_id": f"evt_{uuid.uuid4().hex}",
            "type": "payment.failed" if button == "fail" else "payment.succeeded",
            "payment_ref": charge.ref,
            "amount": charge.amount_bdt,
        },
        separators=(",", ":"),
    )
    deliver_webhook.apply_async([body], countdown=settings.GATEWAY_DELAY_SECONDS if button == "late" else 0)
    if button == "twice":
        deliver_webhook.delay(body)
