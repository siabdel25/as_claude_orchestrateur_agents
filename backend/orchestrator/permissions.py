"""Droits : connexion obligatoire (réglage global) ; configuration modifiable par les administrateurs seulement."""
from rest_framework.permissions import SAFE_METHODS, BasePermission


def is_admin(user):
    return bool(user and user.is_authenticated and user.is_staff)


class IsAdminOrReadOnly(BasePermission):
    """Lecture pour tout utilisateur connecté (listes de l'interface) ; écriture réservée aux administrateurs."""

    message = "Réservé aux administrateurs."

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        return request.method in SAFE_METHODS or is_admin(request.user)


class ClientPermission(IsAdminOrReadOnly):
    """Tout utilisateur connecté peut créer un client (formulaire de mission) ; modifier ou retirer : administrateurs."""

    def has_permission(self, request, view):
        if request.method == "POST" and request.user and request.user.is_authenticated:
            return True
        return super().has_permission(request, view)
