from django.conf import settings


MFA_MESSAGE = "Connectez-vous avec votre application d’authentification pour utiliser les droits administrateur."


def admin_mfa_mode():
    return getattr(settings, "ADMIN_MFA_MODE", "off")


def admin_mfa_satisfied(decoded_token):
    if admin_mfa_mode() != "required":
        return True
    # Read the second factor on the current sign-in, not the user's enrollment list.
    firebase_claims = decoded_token.get("firebase") if isinstance(decoded_token, dict) else None
    return isinstance(firebase_claims, dict) and firebase_claims.get("sign_in_second_factor") == "totp"
