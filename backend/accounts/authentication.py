from rest_framework import authentication


class SessionAuthentication(authentication.SessionAuthentication):
    """DRF answers 403 when nobody is signed in. With this header it answers 401."""

    def authenticate_header(self, request) -> str:
        return "Session"
