from django.conf import settings
from django.core.cache import cache
from rest_framework.throttling import BaseThrottle

from common import clock


class PerMinuteThrottle(BaseThrottle):
    """Fixed one-minute window. Redis INCR is atomic, so parallel requests cannot slip through."""

    scope = ""
    setting = ""

    def identity(self, request) -> str:
        return str(request.user.pk)

    def allow_request(self, request, view) -> bool:
        window, self.elapsed = divmod(int(clock.now().timestamp()), 60)
        key = f"throttle:{self.scope}:{self.identity(request)}:{window}"
        cache.add(key, 0, timeout=120)
        return cache.incr(key) <= getattr(settings, self.setting)

    def wait(self) -> int:
        return 60 - self.elapsed


class HoldThrottle(PerMinuteThrottle):
    scope = "holds"
    setting = "HOLD_REQUESTS_PER_MINUTE"


class LoginThrottle(PerMinuteThrottle):
    scope = "login"
    setting = "LOGIN_ATTEMPTS_PER_MINUTE"

    def identity(self, request) -> str:
        return str(request.data.get("email", "")).strip().lower()[:254]
