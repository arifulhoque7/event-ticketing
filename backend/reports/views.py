from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsOrganizer
from bookings.models import Booking
from catalog.models import Event
from reports import queries

PAGE_SIZE = 25


class DateRange(serializers.Serializer):
    first = serializers.DateField()
    last = serializers.DateField()

    def validate(self, data):
        if not 0 <= (data["last"] - data["first"]).days <= 366:
            raise serializers.ValidationError("Choose a range of 1 to 367 days, first day first.")
        return data


class BookingFilter(DateRange):
    email = serializers.CharField(max_length=254, allow_blank=True, default="")
    status = serializers.ChoiceField(Booking.Status.choices, allow_blank=True, default="")
    before = serializers.IntegerField(min_value=1, default=None)
    size = serializers.IntegerField(min_value=1, max_value=100, default=PAGE_SIZE)


class OrganizerView(APIView):
    permission_classes = [IsOrganizer]

    def own_event(self, event_id: int) -> Event:
        return get_object_or_404(Event, pk=event_id, organizer=self.request.user)


class SummaryView(OrganizerView):
    def get(self, request, event_id: int):
        event = self.own_event(event_id)
        data = DateRange(data=request.query_params)
        data.is_valid(raise_exception=True)
        first, last = data.validated_data["first"], data.validated_data["last"]
        return Response(
            {
                "days": queries.sales_per_day(event, first, last),
                "sections": queries.sales_per_section(event, first, last),
                "refunds_poisha": queries.refunds_paid(event, first, last),
            }
        )


class BookingListView(OrganizerView):
    def get(self, request, event_id: int):
        event = self.own_event(event_id)
        data = BookingFilter(data=request.query_params)
        data.is_valid(raise_exception=True)
        filters = dict(data.validated_data)
        size = filters.pop("size")
        # one extra row tells us whether there is a next page, without counting everything
        rows = list(queries.booking_page(event, size=size + 1, **filters))
        page = rows[:size]
        return Response(
            {
                "bookings": [
                    {
                        "id": b.pk,
                        "email": b.customer.email,
                        "status": b.status,
                        "held_at": b.held_at.isoformat(),
                        "seats": [
                            s.seat.label
                            for s in sorted(b.seats.all(), key=lambda s: (s.seat.row.position, s.seat.number))
                        ],
                        "payable_poisha": b.payable_poisha,
                    }
                    for b in page
                ],
                "next_before": page[-1].pk if len(rows) > size else None,
            }
        )
