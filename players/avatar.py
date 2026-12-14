"""Versioned cosmetic appearance. No remote images, executable SVG or gameplay fields."""
from copy import deepcopy
import json
from pathlib import Path

CATALOG = json.loads(Path(__file__).with_name("avatar_catalog.json").read_text(encoding="utf-8"))
DEFAULT_AVATAR = CATALOG["defaults"]
OPTIONS = CATALOG["options"]
REQUIRED = set(CATALOG.get("required", DEFAULT_AVATAR))


def validate_avatar(value):
    if not isinstance(value, dict) or (not REQUIRED <= set(value) or set(value) - set(DEFAULT_AVATAR)) or type(value.get("version")) is not int or value["version"] != 1:
        raise ValueError("Choisissez une apparence complète dans l’atelier.")
    for key in DEFAULT_AVATAR:
        if key == "version" or key not in value:
            continue
        if not isinstance(value[key], str) or value[key] not in {option["id"] for option in OPTIONS[key]}:
            raise ValueError("Une option d’apparence n’est plus disponible. Rechargez l’atelier.")
    return {key: value.get(key, default) for key, default in DEFAULT_AVATAR.items()}


def resolve_avatar(value=None, portrait="wanderer"):
    fallback = {**DEFAULT_AVATAR, **CATALOG["legacy"].get(portrait, {})}
    if not isinstance(value, dict) or type(value.get("version")) is not int or value.get("version") != 1:
        return deepcopy(fallback)
    return {key: 1 if key == "version" else value.get(key) if isinstance(value.get(key), str) and
            value[key] in {item["id"] for item in OPTIONS[key]} else fallback[key] for key in DEFAULT_AVATAR}


def preserve_optional_choices(value, previous):
    """An older editor may omit new controls; omission must not erase saved choices."""
    if not isinstance(value, dict):
        return value
    current = resolve_avatar(previous)
    return {**{key: current[key] for key in DEFAULT_AVATAR if key not in REQUIRED}, **value}


def attach_avatars(rows, *, hide_ids=False, bank=None):
    """One projected lookup for an entire list; never expose registration histories."""
    from economy.store import get_bank
    rows = [dict(row) for row in rows]
    ids = list({row["id"] for row in rows if row.get("id")})
    if not ids:
        return rows
    profiles = (bank or get_bank()).db.player_registration_profiles.find(
        {"id": {"$in": ids}, "status": "ACTIVE"}, {"_id": 0, "id": 1, "avatar": 1, "portrait": 1})
    by_id = {profile["id"]: resolve_avatar(profile.get("avatar"), profile.get("portrait", "wanderer")) for profile in profiles}
    for row in rows:
        row["avatar"] = by_id.get(row.get("id"), resolve_avatar())
        if hide_ids:
            row.pop("id", None)
    return rows
