from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsCustomer
from bookings import pricing, services
from bookings.live import seat_states
from bookings.models import Booking
from bookings.serializers import (
    BOOKING_RELATIONS,
    BestSeatsRequest,
    CancelRequest,
    HoldRequest,
    PreviewRequest,
    booking_json,
    price_json,
)
from catalog.access import visible_events
from catalog.models import Event, Seat
from common import clock
from common.throttling import HoldThrottle


def own_booking(request, booking_id: int) -> Booking:
    """Somebody else's booking gives 404, so its existence is not revealed."""
    bookings = Booking.objects.filter(customer=request.user).prefetch_related(*BOOKING_RELATIONS)
    return get_object_or_404(bookings, pk=booking_id)


class EventsView(APIView):
    def get(self, request):
        events = visible_events(request.user).order_by("starts_at", "pk")
        if request.user.role == User.Role.CUSTOMER:
            events = events.filter(starts_at__gt=clock.now())
        return Response({"events": [event_json(event) for event in events[:100]]})


def event_json(event: Event) -> dict:
    return {
        "id": event.pk,
        "name": event.name,
        "starts_at": event.starts_at.isoformat(),
        "timezone": event.timezone,
        "max_seats": event.max_seats_per_booking,
        "hold_minutes": event.hold_minutes,
    }


class SeatMapView(APIView):
    def get(self, request, event_id: int):
        # The version is read first. A change that commits after this line has a higher version, so its
        # message is applied again on top of a map that may already contain it, which does no harm.
        event = get_object_or_404(visible_events(request.user), pk=event_id)
        states = seat_states({"seat__event": event})
        now = clock.now()
        sections = event.sections.prefetch_related(
            Prefetch("rows__seats", queryset=Seat.objects.order_by("number"))
        )
        my_hold = (
            Booking.objects.filter(
                customer=request.user, event=event, status=Booking.Status.HELD, expires_at__gt=now
            )
            .order_by("-pk")
            .first()
        )
        return Response(
            {
                "server_time": now.isoformat(),
                "version": event.seat_version,
                "event": event_json(event),
                "promotions": [
                    {
                        "name": p.name,
                        "rate_bps": p.rate_bps,
                        "min_seats": p.min_seats,
                        "sections": [section.name for section in p.sections.all()],
                        "ends_at": p.ends_at and p.ends_at.isoformat(),
                    }
                    for p in event.promotions.prefetch_related("sections")
                    if not p.coupon_code and (p.ends_at is None or now < p.ends_at)
                ],
                "my_hold": my_hold and {"booking": my_hold.pk, "expires_at": my_hold.expires_at.isoformat()},
                "sections": [
                    {
                        "id": section.pk,
                        "name": section.name,
                        "price_poisha": section.price_poisha,
                        "rows": [
                            {
                                "label": row.label,
                                "seats": [
                                    {
                                        "label": seat.label,
                                        "number": seat.number,
                                        **states.get(seat.pk, {"state": "free"}),
                                    }
                                    for seat in row.seats.all()
                                ],
                            }
                            for row in section.rows.all()
                        ],
                    }
                    for section in sections
                ],
            }
        )


class PreviewView(APIView):
    """Price and rule check for a selection, before the customer holds it."""

    permission_classes = [IsCustomer]

    def post(self, request, event_id: int):
        event = get_object_or_404(Event, pk=event_id)
        data = PreviewRequest(data=request.data)
        data.is_valid(raise_exception=True)
        coupon = data.validated_data["coupon"]
        violations, quote = services.preview(event, data.validated_data["seats"], coupon)
        return Response({"violations": violations, "price": quote and price_json(quote, event, coupon)})


class BestSeatsView(APIView):
    permission_classes = [IsCustomer]

    def get(self, request, event_id: int):
        event = get_object_or_404(Event, pk=event_id)
        data = BestSeatsRequest(data=request.query_params)
        data.is_valid(raise_exception=True)
        seats = services.find_best_seats(event, data.validated_data["section"], data.validated_data["count"])
        return Response({"seats": seats})


class HoldsView(APIView):
    permission_classes = [IsCustomer]
    throttle_classes = [HoldThrottle]

    def post(self, request):
        key = request.headers.get("Idempotency-Key", "").strip()
        if not key or len(key) > 100:
            return Response({"detail": "Send an Idempotency-Key header of 1 to 100 characters."}, status=400)
        data = HoldRequest(data=request.data)
        data.is_valid(raise_exception=True)
        event = get_object_or_404(Event, pk=data.validated_data["event"])
        try:
            booking, _ = services.create_hold(
                request.user, event, data.validated_data["seats"], data.validated_data["coupon"], key
            )
        except services.HoldRejected as rejected:
            return Response(
                {"detail": "These seats cannot be booked together.", "violations": rejected.violations, "taken": rejected.taken},
                status=409 if rejected.taken else 422,
            )
        except services.IdempotencyKeyReused:
            return Response({"detail": "This Idempotency-Key was used for a different request."}, status=422)
        return Response(booking_json(own_booking(request, booking.pk)), status=201)


class BookingsView(APIView):
    permission_classes = [IsCustomer]

    def get(self, request):
        bookings = request.user.bookings.prefetch_related(*BOOKING_RELATIONS).order_by("-pk")[:50]
        return Response({"bookings": [booking_json(b) for b in bookings]})


class BookingView(APIView):
    permission_classes = [IsCustomer]

    def get(self, request, booking_id: int):
        booking = own_booking(request, booking_id)
        now = clock.now()
        tiers = [(tier.min_hours_before, tier.rate_bps) for tier in booking.event.refund_tiers.all()]
        return Response(
            {
                **booking_json(booking),
                "server_time": now.isoformat(),
                "refund_rate_bps": pricing.refund_rate_bps(tiers, booking.event.starts_at, now),
            }
        )


class ReleaseView(APIView):
    permission_classes = [IsCustomer]

    def post(self, request, booking_id: int):
        try:
            services.release_hold(own_booking(request, booking_id))
        except services.CancelRejected as rejected:
            return Response({"detail": str(rejected)}, status=409)
        return Response(status=204)


class CancelView(APIView):
    permission_classes = [IsCustomer]

    def post(self, request, booking_id: int):
        booking = own_booking(request, booking_id)
        data = CancelRequest(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            services.cancel_seats(booking, data.validated_data["seats"])
        except services.CancelRejected as rejected:
            return Response({"detail": str(rejected)}, status=409)
        return Response(booking_json(own_booking(request, booking_id)))
