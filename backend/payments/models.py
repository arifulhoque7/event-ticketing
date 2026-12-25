from django.db import models
from django.db.models import Q

from bookings.models import Booking, IllegalTransition


class Payment(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        FAILED = "failed"
        AMOUNT_MISMATCH = "amount_mismatch"
        SUCCEEDED = "succeeded"
        REFUND_DUE = "refund_due"

    # Money that arrived is final. A failure is not: its success event may still be on the way.
    TRANSITIONS = {
        Status.PENDING: {Status.FAILED, Status.AMOUNT_MISMATCH, Status.SUCCEEDED, Status.REFUND_DUE},
        Status.FAILED: {Status.AMOUNT_MISMATCH, Status.SUCCEEDED, Status.REFUND_DUE},
        Status.AMOUNT_MISMATCH: {Status.SUCCEEDED, Status.REFUND_DUE},
        Status.SUCCEEDED: set(),
        Status.REFUND_DUE: set(),
    }

    booking = models.ForeignKey(Booking, models.PROTECT, related_name="payments")
    ref = models.CharField(max_length=40, unique=True)
    amount_bdt = models.PositiveBigIntegerField()
    status = models.CharField(max_length=20, choices=Status, default=Status.PENDING)
    problem = models.CharField(max_length=300, blank=True)  # shown to the organizer
    created_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["booking"], condition=Q(status="pending"), name="one_pending_payment_per_booking"
            ),
            models.UniqueConstraint(
                fields=["booking"], condition=Q(status="succeeded"), name="booking_paid_once"
            ),
        ]

    def can_become(self, to: str) -> bool:
        return to in self.TRANSITIONS[self.status]

    def transition(self, to: str, problem: str = "") -> None:
        if not self.can_become(to):
            raise IllegalTransition(f"payment {self.ref}: {self.status} -> {to}")
        self.status, self.problem = to, problem
        self.save(update_fields=["status", "problem"])


class WebhookEvent(models.Model):
    """Every correctly signed delivery, repeats included. Rows are only ever added."""

    class Outcome(models.TextChoices):
        APPLIED = "applied"
        IGNORED = "ignored"
        AMOUNT_MISMATCH = "amount_mismatch"
        REFUND_DUE = "refund_due"
        UNKNOWN_PAYMENT = "unknown_payment"
        INVALID = "invalid"

    event_id = models.CharField(max_length=100, db_index=True)
    payment = models.ForeignKey(Payment, models.PROTECT, null=True, related_name="webhook_events")
    raw_body = models.BinaryField()
    outcome = models.CharField(max_length=20, choices=Outcome)
    received_at = models.DateTimeField()
