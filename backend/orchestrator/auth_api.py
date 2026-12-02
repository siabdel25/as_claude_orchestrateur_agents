"""Connexion : session pour l'interface (avec CSRF), jeton pour l'API et les scripts."""
from django.contrib.auth import authenticate, login, logout
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView


def user_payload(user):
    if not (user and user.is_authenticated):
        return {"authenticated": False}
    return {"authenticated": True, "username": user.get_username(), "is_admin": user.is_staff}


class CsrfView(APIView):
    """Dépose le cookie csrftoken (à appeler avant la connexion)."""

    permission_classes = [AllowAny]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"detail": "ok"})


class MeView(APIView):
    permission_classes = [AllowAny]

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response(user_payload(request.user))


@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    """Connexion par identifiant et mot de passe ; CSRF exigé même sans session ; essais limités (LOGIN_THROTTLE)."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        username = str(request.data.get("username", "")).strip()
        password = str(request.data.get("password", ""))
        user = authenticate(request, username=username, password=password)
        if user is None or not user.is_active:
            return Response({"detail": "Identifiant ou mot de passe incorrect."}, status=status.HTTP_400_BAD_REQUEST)
        login(request, user)
        return Response(user_payload(user))


class LogoutView(APIView):
    def post(self, request):
        logout(request)
        return Response({"authenticated": False})


class TokenView(APIView):
    """Jeton d'API de l'utilisateur connecté (créé au besoin) ; DELETE le révoque. En-tête : Authorization: Token <jeton>."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        token, _ = Token.objects.get_or_create(user=request.user)
        return Response({"token": token.key})

    def delete(self, request):
        Token.objects.filter(user=request.user).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
