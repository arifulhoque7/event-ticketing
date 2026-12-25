from django.http import HttpResponse
from django.urls import path

from accounts.views import LoginView, LogoutView, MeView
from bookings.views import BookingsView, BookingView, CancelView, HoldsView
from gateway.views import pay_page
from payments.views import PaymentProblemsView, StartPaymentView, payment_webhook

urlpatterns = [
    path("health", lambda request: HttpResponse("ok")),
    path("auth/me", MeView.as_view()),
    path("auth/login", LoginView.as_view()),
    path("auth/logout", LogoutView.as_view()),
    path("holds", HoldsView.as_view()),
    path("bookings", BookingsView.as_view()),
    path("bookings/<int:booking_id>", BookingView.as_view()),
    path("bookings/<int:booking_id>/cancel", CancelView.as_view()),
    path("bookings/<int:booking_id>/payments", StartPaymentView.as_view()),
    path("webhooks/payment", payment_webhook),
    path("organizer/events/<int:event_id>/payment-problems", PaymentProblemsView.as_view()),
    path("gateway/pay/<str:ref>", pay_page),
]
