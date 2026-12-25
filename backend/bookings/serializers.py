from rest_framework import serializers

from bookings.models import Booking


class HoldRequest(serializers.Serializer):
    event = serializers.IntegerField(min_value=1)
    seats = serializers.ListField(child=serializers.CharField(max_length=20), min_length=1, max_length=100)
    coupon = serializers.CharField(max_length=40, allow_blank=True, default="")


class PreviewRequest(serializers.Serializer):
    seats = serializers.ListField(child=serializers.CharField(max_length=20), min_length=1, max_length=100)
    coupon = serializers.CharField(max_length=40, allow_blank=True, default="")


class BestSeatsRequest(serializers.Serializer):
    section = serializers.IntegerField(min_value=1)
    count = serializers.IntegerField(min_value=1, max_value=100)


class CancelRequest(serializers.Serializer):
    seats = serializers.ListField(child=serializers.CharField(max_length=20), min_length=1, max_length=100)


BOOKING_RELATIONS = ("event__promotions", "seats__seat__row", "seats__ticket", "seats__refund", "payments")
MONEY_FIELDS = ("gross", "early_bird", "subtotal", "discount", "service_fee", "vat", "payable")


def price_json(source, event, coupon: str, suffix: str = "") -> dict:
    """The breakdown of a Quote, or of a Booking (whose fields end in _poisha)."""
    promotion = next((p for p in event.promotions.all() if p.code == source.discount_code), None)
    return {
        **{f"{name}_poisha": getattr(source, name + suffix) for name in MONEY_FIELDS},
        "discount_code": source.discount_code,
        "discount_name": promotion.name if promotion else "",
        "coupon_not_used": bool(coupon) and not (promotion and promotion.coupon_code == coupon),
    }


def booking_json(booking: Booking) -> dict:
    """Load the booking with prefetch_related(*BOOKING_RELATIONS) to keep the query count fixed."""
    seats = sorted(booking.seats.all(), key=lambda s: (s.seat.row.position, s.seat.number))
    refunds = {s.pk: s.refund for s in seats if hasattr(s, "refund")}
    return {
        "id": booking.pk,
        "event": {
            "id": booking.event_id,
            "name": booking.event.name,
            "starts_at": booking.event.starts_at.isoformat(),
            "timezone": booking.event.timezone,
        },
        "status": booking.status,
        "held_at": booking.held_at.isoformat(),
        "expires_at": booking.expires_at.isoformat(),
        "paid_at": booking.paid_at and booking.paid_at.isoformat(),
        "coupon": booking.coupon_code,
        "price": price_json(booking, booking.event, booking.coupon_code, "_poisha"),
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
