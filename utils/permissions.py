from rest_framework.permissions import BasePermission
from firebase_admin import auth
from players.models import Player
from .admin_mfa import MFA_MESSAGE, admin_mfa_satisfied
from .firebase_setup import initialize_firebase

# Initialisation de Firebase Admin SDK
initialize_firebase()

class IsRenbloodAdmin(BasePermission):
    """
    Allows access only to admin users.
    """

    def has_permission(self, request, view):
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            return False

        id_token = auth_header.split('Bearer ')[1]

        try:
            decoded_token = auth.verify_id_token(id_token)
            uid = decoded_token['uid']
            
            player = Player.objects.get(id=uid)
            
        except Exception:
            return False
        if player.rank != 'Admin':
            return False
        if not admin_mfa_satisfied(decoded_token):
            self.message = MFA_MESSAGE
            self.code = "MFA_REQUIRED"
            return False
        return True
