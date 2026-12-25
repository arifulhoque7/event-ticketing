from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsCustomer, IsOrganizer
from bookings.views import own_booking
from catalog.models import Event
from common import clock
from payments import services, signature
from payments.models import Payment, WebhookEvent


class StartPaymentView(APIView):
    permission_classes = [IsCustomer]

    def post(self, request, booking_id: int):
        try:
            payment = services.start_payment(own_booking(request, booking_id))
        except services.PaymentRejected as rejected:
            return Response({"detail": str(rejected)}, status=409)
        return Response({"ref": payment.ref, "pay_url": f"/gateway/pay/{payment.ref}"}, status=201)


@csrf_exempt  # the gateway has no session; the signature proves who is calling
@require_POST
def payment_webhook(request):
    if not signature.is_valid(
        settings.PAYMENT_WEBHOOK_SECRET,
        request.headers.get("X-Timestamp", ""),
        request.headers.get("X-Signature", ""),
        request.body,
        clock.now(),
    ):
        return JsonResponse({"detail": "Bad signature or timestamp."}, status=401)
    outcome = services.receive_event(request.body)
    if outcome == WebhookEvent.Outcome.INVALID:
        return JsonResponse({"detail": "Unreadable event."}, status=400)
    return HttpResponse(status=200)


class PaymentProblemsView(APIView):
    """Payments that need an organizer: wrong amount, or money to give back."""

    permission_classes = [IsOrganizer]

    def get(self, request, event_id: int):
        event = get_object_or_404(Event, pk=event_id, organizer=request.user)
        problems = (
            Payment.objects.filter(
                booking__event=event, status__in=[Payment.Status.AMOUNT_MISMATCH, Payment.Status.REFUND_DUE]
            )
            .select_related("booking__customer")
            .order_by("-pk")[:200]
        )
        return Response(
            {
                "problems": [
                    {
                        "ref": p.ref,
                        "booking": p.booking_id,
                        "customer": p.booking.customer.email,
                        "status": p.status,
                        "amount_bdt": p.amount_bdt,
                        "problem": p.problem,
                    }
                    for p in problems
                ]
            }
        )
