from rest_framework import serializers

from bookings.models import Booking


class HoldRequest(serializers.Serializer):
    event = serializers.IntegerField(min_value=1)
    seats = serializers.ListField(child=serializers.CharField(max_length=20), min_length=1, max_length=100)
    coupon = serializers.CharField(max_length=40, allow_blank=True, default="")


class CancelRequest(serializers.Serializer):
    seats = serializers.ListField(child=serializers.CharField(max_length=20), min_length=1, max_length=100)


BOOKING_RELATIONS = ("seats__seat__row", "seats__ticket", "seats__refund", "payments")


def booking_json(booking: Booking) -> dict:
    """Load the booking with prefetch_related(*BOOKING_RELATIONS) to keep the query count fixed."""
    seats = sorted(booking.seats.all(), key=lambda s: (s.seat.row.position, s.seat.number))
    refunds = {s.pk: s.refund for s in seats if hasattr(s, "refund")}
    return {
        "id": booking.pk,
        "event": booking.event_id,
        "status": booking.status,
        "held_at": booking.held_at.isoformat(),
        "expires_at": booking.expires_at.isoformat(),
        "paid_at": booking.paid_at and booking.paid_at.isoformat(),
        "coupon": booking.coupon_code,
        "price": {
            "gross_poisha": booking.gross_poisha,
            "early_bird_poisha": booking.early_bird_poisha,
            "subtotal_poisha": booking.subtotal_poisha,
            "discount_poisha": booking.discount_poisha,
            "discount_code": booking.discount_code,
            "service_fee_poisha": booking.service_fee_poisha,
            "vat_poisha": booking.vat_poisha,
            "payable_poisha": booking.payable_poisha,
        },
        "seats": [
            {
                "label": s.seat.label,
                "price_poisha": s.price_poisha,
                "early_bird_poisha": s.early_bird_poisha,
                "net_poisha": s.net_poisha,
                "ticket": str(s.ticket.code) if hasattr(s, "ticket") else None,
                "refund_poisha": refunds[s.pk].amount_poisha if s.pk in refunds else None,
            }
            for s in seats
        ],
        "refunded_poisha": sum(r.amount_poisha for r in refunds.values()),
        "payments": [
            {"ref": p.ref, "status": p.status, "amount_bdt": p.amount_bdt}
            for p in sorted(booking.payments.all(), key=lambda p: p.pk)
        ],
    }
