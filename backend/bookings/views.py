from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsCustomer
from bookings import services
from bookings.models import Booking
from bookings.serializers import BOOKING_RELATIONS, CancelRequest, HoldRequest, booking_json
from catalog.models import Event
from common import clock
from common.throttling import HoldThrottle


def own_booking(request, booking_id: int) -> Booking:
    """Somebody else's booking gives 404, so its existence is not revealed."""
    bookings = Booking.objects.filter(customer=request.user).prefetch_related(*BOOKING_RELATIONS)
    return get_object_or_404(bookings, pk=booking_id)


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
                {"detail": "Hold refused.", "violations": rejected.violations, "taken": rejected.taken},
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
        booking = booking_json(own_booking(request, booking_id))
        return Response({**booking, "server_time": clock.now().isoformat()})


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
