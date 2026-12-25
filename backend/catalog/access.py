from django.db.models import QuerySet

from accounts.models import User
from catalog.models import Event


def visible_events(user) -> QuerySet[Event]:
    """Customers can see every event, organizers only their own. REST and WebSocket both use this."""
    if user.role == User.Role.ORGANIZER:
        return Event.objects.filter(organizer=user)
    return Event.objects.all()
