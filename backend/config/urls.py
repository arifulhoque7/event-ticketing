from django.http import HttpResponse
from django.urls import path

from accounts.views import LoginView, LogoutView, MeView
from bookings.views import (
    BestSeatsView,
    BookingsView,
    BookingView,
    CancelView,
    EventsView,
    HoldsView,
    PreviewView,
    ReleaseView,
    SeatMapView,
)
from gateway.views import pay_page
from payments.views import PaymentProblemsView, StartPaymentView, payment_webhook
from reports.views import BookingListView, SummaryView

urlpatterns = [
    path("health", lambda request: HttpResponse("ok")),
    path("auth/me", MeView.as_view()),
    path("auth/login", LoginView.as_view()),
    path("auth/logout", LogoutView.as_view()),
    path("events", EventsView.as_view()),
    path("events/<int:event_id>/seat-map", SeatMapView.as_view()),
    path("events/<int:event_id>/preview", PreviewView.as_view()),
    path("events/<int:event_id>/best-seats", BestSeatsView.as_view()),
    path("holds", HoldsView.as_view()),
    path("bookings", BookingsView.as_view()),
    path("bookings/<int:booking_id>", BookingView.as_view()),
    path("bookings/<int:booking_id>/cancel", CancelView.as_view()),
    path("bookings/<int:booking_id>/release", ReleaseView.as_view()),
    path("bookings/<int:booking_id>/payments", StartPaymentView.as_view()),
    path("organizer/events/<int:event_id>/summary", SummaryView.as_view()),
    path("organizer/events/<int:event_id>/bookings", BookingListView.as_view()),
    path("webhooks/payment", payment_webhook),
    path("organizer/events/<int:event_id>/payment-problems", PaymentProblemsView.as_view()),
    path("gateway/pay/<str:ref>", pay_page),
]
