from rest_framework.permissions import BasePermission, SAFE_METHODS
from firebase_admin import auth
from utils.firebase_tokens import verify_firebase_token
from players.models import Player
from .admin_mfa import MFA_MESSAGE, admin_mfa_satisfied
from .firebase_setup import initialize_firebase

# Initialisation de Firebase Admin SDK
initialize_firebase()

def verified_identity(request):
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        return None
    return verified_token_identity(authorization[7:], request)


def verified_token_identity(raw_token, request=None):
    if not isinstance(raw_token, str) or not raw_token:
        return None
    try:
        token = verify_firebase_token(raw_token, request)
        return token, Player.objects.get(id=token["uid"])
    except Exception:
        return None


class IsRenbloodAdmin(BasePermission):
    """
    Allows access only to admin users.
    """

    def has_permission(self, request, view):
        identity = verified_identity(request)
        if not identity:
            return False
        return self.admin_access(*identity)

    def admin_access(self, decoded_token, player):
        if player.rank != 'Admin':
            return False
        if not admin_mfa_satisfied(decoded_token):
            self.message = MFA_MESSAGE
            self.code = "MFA_REQUIRED"
            return False
        return True


class AdminWriteAccess(IsRenbloodAdmin):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or super().has_permission(request, view)


class PlayerStatsAccess(IsRenbloodAdmin):
    def has_permission(self, request, view):
        identity = verified_identity(request)
        if not identity:
            return False
        token, player = identity
        if str(player.id) == view.kwargs.get("pk"):
            if view.action == "initialize_stats_bonus":
                return True
            if (view.action == "add_bonus" and isinstance(request.data, dict)
                    and request.data.get("type") == "COMP" and request.data.get("count") == 5):
                return True
        return self.admin_access(token, player)
