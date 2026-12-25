from django.contrib.auth import authenticate, login, logout
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from common.throttling import LoginThrottle


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(max_length=128, trim_whitespace=False)


def user_json(user) -> dict:
    return {"id": user.pk, "email": user.email, "role": user.role}


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [LoginThrottle]

    def post(self, request):
        data = LoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        user = authenticate(
            request,
            username=data.validated_data["email"].lower(),
            password=data.validated_data["password"],
        )
        if user is None:
            return Response({"detail": "Wrong email or password."}, status=400)
        login(request, user)
        return Response(user_json(user))


class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response(status=204)


@method_decorator(ensure_csrf_cookie, name="dispatch")
class MeView(APIView):
    """The browser calls this first: it learns who is signed in and receives the CSRF cookie."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"user": user_json(request.user) if request.user.is_authenticated else None})
