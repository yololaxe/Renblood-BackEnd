from django.conf import settings
from django.http import JsonResponse
from firebase_admin import auth
from utils.firebase_tokens import verify_firebase_token


class AccountMfaMiddleware:
    """Require a signed TOTP session for web API access after account bootstrap."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if getattr(settings, "ACCOUNT_MFA_MODE", "off") != "required":
            return self.get_response(request)
        if request.method == "OPTIONS" or (
            request.path_info == "/players/onboarding/session/" and request.method == "POST"
        ):
            return self.get_response(request)
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or header[7:].count(".") != 2:
            # Existing handlers continue to authenticate public and Minecraft requests.
            return self.get_response(request)
        try:
            token = verify_firebase_token(header[7:], request)
        except Exception:
            return JsonResponse({"code": "AUTH_REQUIRED", "message": "Reconnectez-vous avec Google."}, status=401)
        firebase = token.get("firebase")
        if not isinstance(firebase, dict) or firebase.get("sign_in_second_factor") != "totp":
            return JsonResponse({
                "code": "MFA_REQUIRED",
                "message": "Configurez votre application puis reconnectez-vous avec son code pour continuer.",
            }, status=403)
        return self.get_response(request)
