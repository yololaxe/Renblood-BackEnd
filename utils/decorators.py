from functools import wraps
import secrets

from django.conf import settings
from django.db.models import Q
from django.http import JsonResponse
from firebase_admin import auth
from utils.firebase_tokens import verify_firebase_token
from players.models import Player
from .admin_mfa import MFA_MESSAGE, admin_mfa_satisfied
from .firebase_setup import initialize_firebase

# Initialisation de Firebase Admin SDK
initialize_firebase()

def admin_required(view_func):
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        # 1. Vérifier la présence du token
        auth_header = request.headers.get('Authorization')
        if not auth_header or not auth_header.startswith('Bearer '):
            return JsonResponse({'error': 'Authorization header manquant ou invalide'}, status=401)

        id_token = auth_header[7:]

        try:
            # 2. Vérifier le token avec Firebase
            decoded_token = verify_firebase_token(id_token, request)
            uid = decoded_token['uid']

            # 3. Récupérer le joueur
            try:
                player = Player.objects.get(id=uid)
            except Player.DoesNotExist:
                return JsonResponse({'error': 'Joueur non trouvé'}, status=403)

            # 4. Vérifier le rang Admin
            if player.rank != 'Admin':
                return JsonResponse({'error': 'Accès refusé. Administrateur requis.'}, status=403)
            if not admin_mfa_satisfied(decoded_token):
                return JsonResponse({"code": "MFA_REQUIRED", "message": MFA_MESSAGE}, status=403)
            
            # Ajoute l'admin authentifié à la requête pour un usage ultérieur si besoin
            request.admin_user = player

        except (auth.InvalidIdTokenError, ValueError, KeyError):
            return JsonResponse({'error': 'Token Firebase invalide'}, status=401)
        except Exception:
            return JsonResponse({'error': 'Vérification temporairement indisponible.'}, status=503)

        return view_func(request, *args, **kwargs)
    return _wrapped_view


def player_or_admin_required(view_func):
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        player_id = kwargs.get("player_id") or kwargs.get("firebase_uid")
        if not player_id:
            return JsonResponse({"error": "Identifiant joueur manquant"}, status=400)
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JsonResponse({"error": "Authentification requise"}, status=401)
        try:
            decoded_token = verify_firebase_token(auth_header.split("Bearer ", 1)[1], request)
            requester = Player.objects.get(id=decoded_token["uid"])
        except auth.InvalidIdTokenError:
            return JsonResponse({"error": "Token Firebase invalide"}, status=401)
        except Player.DoesNotExist:
            return JsonResponse({"error": "Joueur introuvable"}, status=403)
        except Exception:
            return JsonResponse({"error": "Echec de verification de l'identite"}, status=401)
        if requester.id != player_id and requester.rank != "Admin":
            return JsonResponse({"error": "Acces refuse"}, status=403)
        if requester.id != player_id and not admin_mfa_satisfied(decoded_token):
            return JsonResponse({"code": "MFA_REQUIRED", "message": MFA_MESSAGE}, status=403)
        request.authenticated_player = requester
        return view_func(request, *args, **kwargs)
    return _wrapped_view


def _request_api_key(request):
    authorization = request.headers.get("Authorization", "")
    if authorization:
        return authorization[7:] if authorization.startswith("Bearer ") else None
    return request.headers.get("X-API-KEY")


def _has_server_api_key(request):
    expected_api_key = getattr(settings, "API_KEY_RENBLOOD", None)
    supplied_api_key = _request_api_key(request)
    return bool(
        expected_api_key
        and supplied_api_key
        and secrets.compare_digest(str(expected_api_key).encode(), str(supplied_api_key).encode())
    )


def minecraft_admin_or_firebase_admin_required(view_func):
    """
    Accept a website Firebase admin or a Minecraft admin authenticated by the
    shared server API key.
    """
    firebase_protected_view = admin_required(view_func)

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if _has_server_api_key(request):
            minecraft_identity = (
                request.headers.get("X-Minecraft-UUID")
                or request.headers.get("X-Minecraft-Id")
                or request.headers.get("X-Minecraft-Username")
                or request.headers.get("X-Minecraft-Pseudo")
            )
            if not minecraft_identity:
                return JsonResponse(
                    {
                        "error": (
                            "Identité Minecraft manquante. Utilisez "
                            "X-Minecraft-UUID ou X-Minecraft-Username."
                        )
                    },
                    status=401,
                )

            try:
                player = Player.objects.get(
                    Q(id_minecraft=minecraft_identity)
                    | Q(pseudo_minecraft=minecraft_identity)
                )
            except Player.DoesNotExist:
                return JsonResponse({"error": "Joueur Minecraft non trouvé"}, status=403)

            if player.rank != "Admin":
                return JsonResponse(
                    {"error": "Accès refusé. Administrateur requis."},
                    status=403,
                )

            request.admin_user = player
            return view_func(request, *args, **kwargs)

        if request.headers.get("X-API-KEY") and not request.headers.get("Authorization"):
            return JsonResponse({"error": "Clé API Minecraft invalide"}, status=401)

        return firebase_protected_view(request, *args, **kwargs)

    return _wrapped_view


def minecraft_api_key_or_firebase_admin_required(view_func):
    """
    Accept a trusted Minecraft server request authenticated by the shared API
    key, or fall back to a website Firebase admin.
    """
    firebase_protected_view = admin_required(view_func)

    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if _has_server_api_key(request):
            return view_func(request, *args, **kwargs)

        if request.headers.get("X-API-KEY") and not request.headers.get("Authorization"):
            return JsonResponse({"error": "Clé API Minecraft invalide"}, status=401)

        return firebase_protected_view(request, *args, **kwargs)

    return _wrapped_view
