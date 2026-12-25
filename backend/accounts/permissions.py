from rest_framework.permissions import IsAuthenticated

from accounts.models import User


class IsCustomer(IsAuthenticated):
    def has_permission(self, request, view) -> bool:
        return super().has_permission(request, view) and request.user.role == User.Role.CUSTOMER


class IsOrganizer(IsAuthenticated):
    def has_permission(self, request, view) -> bool:
        return super().has_permission(request, view) and request.user.role == User.Role.ORGANIZER
