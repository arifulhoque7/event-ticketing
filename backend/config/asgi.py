import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django_app = get_asgi_application()  # loads the apps, so it must run before the imports below

from channels.auth import AuthMiddlewareStack  # noqa: E402
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402
from django.urls import path  # noqa: E402

from bookings.consumers import SeatMapConsumer  # noqa: E402

application = ProtocolTypeRouter(
    {
        "http": django_app,
        # Browsers send cookies on cross-site WebSockets too, so the Origin must be one of ours.
        "websocket": AllowedHostsOriginValidator(
            AuthMiddlewareStack(URLRouter([path("ws/events/<int:event_id>", SeatMapConsumer.as_asgi())]))
        ),
    }
)
