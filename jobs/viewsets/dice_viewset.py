import hashlib
import secrets
import time
from threading import Lock

from pymongo.errors import PyMongoError
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from jobs.dice import DiceError, get_stream, minecraft_uuid, public_event, publish_roll, verified_viewer
from utils.decorators import _has_server_api_key
from utils.permissions import IsRenbloodAdmin


_proofs = {}
_proof_lock = Lock()


def private_feed_allowed(request):
    # The general API key is also used by legacy integrations. Targeted results
    # additionally require the existing server-only Minecraft registration proof.
    server_id = request.headers.get("X-Renblood-Link-Server", "")
    key = request.headers.get("X-Renblood-Link-Key", "")
    if not server_id or len(server_id) > 128 or not key or len(key) > 128:
        return False
    digest = hashlib.sha256(key.encode()).hexdigest()
    now = time.monotonic()
    with _proof_lock:
        previous = _proofs.get((server_id, digest))
        if previous and previous[0] > now:
            return previous[1]
    from economy.store import get_bank
    record = get_bank().db.player_registration_servers.find_one({"_id": server_id, "enabled": True}, {"key_hash": 1})
    allowed = bool(record and secrets.compare_digest(record.get("key_hash", ""), digest))
    with _proof_lock:
        if len(_proofs) >= 128:
            _proofs.clear()
        _proofs[(server_id, digest)] = (now + 30, allowed)
    return allowed


class TrustedMinecraftServer(BasePermission):
    def has_permission(self, request, view):
        return _has_server_api_key(request)


class DiceViewSet(viewsets.ViewSet):
    permission_classes = [IsRenbloodAdmin]

    @action(detail=False, methods=["post"], url_path="roll")
    def roll(self, request):
        try:
            viewer = verified_viewer(request.headers.get("Authorization", "")[7:], admin=True)
            event = publish_roll(request.data, viewer)
            return Response({"result": event["value"], "event": public_event(event)}, status=status.HTTP_200_OK)
        except DiceError as exc:
            code = str(exc)
            return Response({"code": code}, status=403 if code in {"AUTH_REQUIRED", "ADMIN_REQUIRED", "MFA_REQUIRED"} else 400)
        except PyMongoError:
            return Response({"code": "TABLE_UNAVAILABLE"}, status=503)

    @action(detail=False, methods=["post"], url_path="minecraft", permission_classes=[TrustedMinecraftServer])
    def minecraft(self, request):
        data = request.data
        if not isinstance(data, dict):
            return Response({"code": "INVALID_CURSOR"}, status=400)
        cursor = data.get("cursor")
        recipients = data.get("players", [])
        if (cursor is not None and (type(cursor) is not int or cursor < 0 or cursor > 2**53-1)) or not isinstance(recipients, list) or len(recipients) > 512:
            return Response({"code": "INVALID_CURSOR"}, status=400)
        uuids = {minecraft_uuid(value) for value in recipients}
        if None in uuids:
            return Response({"code": "INVALID_TARGET"}, status=400)
        try:
            private = private_feed_allowed(request)
            result = get_stream().game_feed(cursor, uuids if private else set())
            return Response({**result, "private_available": private})
        except PyMongoError:
            return Response({"code": "TABLE_UNAVAILABLE"}, status=503)
