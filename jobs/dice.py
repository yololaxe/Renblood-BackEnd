"""One short-lived shared roll stream, independent of character/economy databases."""
from dataclasses import dataclass
from threading import Lock
import math
import random
import time
from uuid import UUID, uuid4

from pymongo import MongoClient, ReturnDocument

MAX_EVENTS = 128
LIVE_SECONDS = 120
CACHE_SECONDS = 0.75
ATTRIBUTES = {"dodge": "Esquive", "discretion": "Discrétion", "charisma": "Charisme",
              "rethoric": "Rhétorique", "negotiation": "Négociation", "influence": "Influence"}


class DiceError(ValueError):
    pass


def roll_parameters(data):
    if not isinstance(data, dict):
        return None
    low, high, mod = data.get("min", 1), data.get("max", 20), data.get("mod", 0)
    if (type(low) is not int or type(high) is not int or not 1 <= low <= high <= 100
            or type(mod) not in (int, float) or abs(mod) > 2**53 - 101 or not math.isfinite(mod)):
        return None
    return low, high, mod


def minecraft_uuid(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


@dataclass(frozen=True)
class Viewer:
    environment: str
    uid: str
    minecraft: str | None
    expires: int = 0

    def active(self):
        return not self.expires or self.expires > time.time()


def make_event(data, issuer, resolve_target, modifier_for, clock=time.time):
    parameters = roll_parameters(data)
    if parameters is None:
        raise DiceError("INVALID_ROLL")
    low, high, modifier = parameters
    scope = data.get("scope", "ALL")
    if scope not in ("ALL", "PLAYER"):
        raise DiceError("INVALID_TARGET")
    requested_id = data.get("request_id")
    event_id = minecraft_uuid(requested_id) if requested_id is not None else str(uuid4())
    if not event_id:
        raise DiceError("INVALID_ROLL")
    target = None
    label = None
    attribute = data.get("attribute", "") or ""
    if not isinstance(attribute, str) or attribute and attribute not in ATTRIBUTES:
        raise DiceError("INVALID_ATTRIBUTE")
    if scope == "PLAYER":
        player_id = data.get("player_id")
        if not isinstance(player_id, str) or not player_id or len(player_id) > 255:
            raise DiceError("INVALID_TARGET")
        player = resolve_target(player_id)
        if player is None:
            raise DiceError("TARGET_NOT_FOUND")
        target = minecraft_uuid(getattr(player, "id_minecraft", None))
        if not target:
            raise DiceError("TARGET_UNLINKED")
        label = (getattr(player, "pseudo_minecraft", "") or "Personnage")[:100]
        # The server resolves the selected characteristic and ignores browser-supplied bonuses.
        modifier = modifier_for(player, attribute) if attribute else 0
        if roll_parameters({"min": low, "max": high, "mod": modifier}) is None:
            raise DiceError("INVALID_ROLL")
    elif attribute or data.get("player_id"):
        raise DiceError("INVALID_TARGET")
    base = random.randint(low, high)
    return {"id": event_id, "scope": scope, "target": target, "player": label,
            "attribute": ATTRIBUTES.get(attribute), "base": base, "min": low, "max": high,
            "mod": modifier, "value": base + modifier, "created": clock(),
            "issuer_environment": issuer.environment, "issuer_uid": issuer.uid}


def visible_to_web(event, viewer):
    if event["scope"] == "ALL":
        return True
    if viewer is None or not viewer.active():
        return False
    return ((viewer.minecraft is not None and viewer.minecraft == event["target"])
            or (viewer.environment == event["issuer_environment"] and viewer.uid == event["issuer_uid"]))


def public_event(event):
    fields = ("id", "seq", "scope", "player", "attribute", "base", "min", "max", "mod", "value", "created")
    return {"type": "dice_result", **{key: event[key] for key in fields}}


class DiceStream:
    def __init__(self, collection, stream_id="global", clock=time.time):
        self.collection = collection
        self.stream_id = stream_id
        self.clock = clock
        self.lock = Lock()
        self.snapshot = None
        self.cached_until = 0

    def publish(self, event):
        # Deduplication and sequence allocation are atomic across processes and environments.
        # The ring stays bounded even if nobody is listening.
        exists = {"$in": [event["id"], {"$map": {"input": {"$ifNull": ["$events", []]}, "as": "e", "in": "$$e.id"}}]}
        doc = self.collection.find_one_and_update({"_id": self.stream_id}, [
            {"$set": {"_duplicate": exists, "sequence": {"$ifNull": ["$sequence", 0]}, "events": {"$ifNull": ["$events", []]}}},
            {"$set": {"sequence": {"$cond": ["$_duplicate", "$sequence", {"$add": ["$sequence", 1]}]}}},
            {"$set": {"events": {"$cond": ["$_duplicate", "$events", {"$slice": [{"$concatArrays": ["$events", [{"$mergeObjects": [{"$literal": event}, {"seq": "$sequence"}]}]]}, -MAX_EVENTS]}]}}},
            {"$unset": "_duplicate"},
        ], upsert=True, return_document=ReturnDocument.AFTER)
        saved = next(e for e in doc["events"] if e["id"] == event["id"])
        if any(saved[key] != event[key] for key in ("issuer_environment", "issuer_uid", "scope", "target", "attribute", "min", "max", "mod")):
            raise DiceError("ROLL_ID_CONFLICT")
        with self.lock:
            self.snapshot = None
            self.cached_until = 0
        return saved

    def read(self, after):
        with self.lock:
            now = self.clock()
            if self.snapshot is None or now >= self.cached_until:
                self.snapshot = self.collection.find_one({"_id": self.stream_id}, {"sequence": 1, "events": 1}) or {"sequence": 0, "events": []}
                self.cached_until = now + CACHE_SECONDS
            snapshot = self.snapshot
        sequence = snapshot["sequence"]
        if after is None:
            return sequence, []
        # A reset of a test stream or a new database also establishes a fresh cursor.
        if after > sequence:
            return sequence, []
        return sequence, [e for e in snapshot["events"] if e["seq"] > after and e["created"] >= now - LIVE_SECONDS]

    def game_feed(self, after, recipients):
        sequence, events = self.read(after)
        return {"cursor": sequence, "events": [
            {**public_event(e), "target": e["target"]} for e in events
            if e["scope"] == "ALL" or e["target"] in recipients
        ]}


_stream = None
_stream_lock = Lock()


def get_stream():
    global _stream
    if _stream is None:
        with _stream_lock:
            if _stream is None:
                from django.conf import settings
                client = MongoClient(settings.DICE_SHARED_MONGO_URI, serverSelectionTimeoutMS=3000,
                                     connectTimeoutMS=3000, socketTimeoutMS=5000, maxPoolSize=5)
                _stream = DiceStream(client[settings.DICE_SHARED_DB_NAME]["dice_stream"])
    return _stream


def verified_viewer(token, admin=False):
    from django.conf import settings
    from utils.admin_mfa import admin_mfa_satisfied
    from utils.permissions import verified_token_identity
    identity = verified_token_identity(token)
    if not identity:
        raise DiceError("AUTH_REQUIRED")
    decoded, player = identity
    if admin and player.rank != "Admin":
        raise DiceError("ADMIN_REQUIRED")
    claims = decoded.get("firebase", {})
    if not isinstance(claims, dict):
        claims = {}
    if ((getattr(settings, "ACCOUNT_MFA_MODE", "off") == "required" and claims.get("sign_in_second_factor") != "totp")
            or (admin and not admin_mfa_satisfied(decoded))):
        raise DiceError("MFA_REQUIRED")
    return Viewer(settings.DJANGO_ENV, str(player.id), minecraft_uuid(getattr(player, "id_minecraft", None)), decoded.get("exp", 0))


def resolve_target(player_id):
    from players.models import Player
    return Player.objects.filter(id=player_id).first()


def modifier_for(player, attribute):
    from players.stats_views import PlayerStatsViewSet
    existing = (player.real_charact or {}).get(attribute, [])
    if isinstance(existing, dict):
        existing = [existing]
    admin = [entry for entry in existing if isinstance(entry, dict) and entry.get("type") == "Admin"]
    stats = PlayerStatsViewSet()
    bonuses = admin + stats._extract_talent_tree_bonus(player).get(attribute, []) + stats._extract_traits_bonus(player).get(attribute, [])
    return getattr(player, attribute, 0) + sum(entry.get("count", 0) for entry in bonuses)


def publish_roll(data, viewer):
    return get_stream().publish(make_event(data, viewer, resolve_target, modifier_for))
