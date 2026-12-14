"""Preparation rules. No imports of Django, Mongo or the game economy."""
import hashlib
import json
import re
import time
from collections import Counter

from .contracts import normalize_implementation, normalize_objectives

STEPS = ("DRAFT", "INSTALL", "TEST", "READY", "OPEN", "ARCHIVED")
TTL = 1800
ID = re.compile(r"[a-zA-Z0-9._-]{1,50}")
ITEM = re.compile(r"[a-z0-9_.-]+:[a-z0-9_./-]+")
XYZ = re.compile(r"(?:x:)?(-?\d+)\s+(?:y:)?(-?\d+)\s+(?:z:)?(-?\d+)", re.I)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def string(value, limit=160):
    require(isinstance(value, str) and len(value) <= limit, f"Texte attendu, {limit} caractères maximum.")
    return value.strip()


def rows(value, maximum=32):
    require(isinstance(value, list) and len(value) <= maximum, f"Liste attendue, {maximum} entrées maximum.")
    return value


def number(value, maximum=2147483647):
    require(type(value) is int and 0 <= value <= maximum, f"Entier attendu entre 0 et {maximum}.")
    return value


def items(value):
    return [{"itemId": string(i["itemId"]), "count": number(i["count"], 2304)} for i in rows(value)]


def parse_quest(q):
    require(isinstance(q, dict), "Objet quête attendu.")
    out = {k: string(q.get(k) or "", 255) for k in (
        "questId", "name", "category", "type", "parentId", "startNpcId", "completionNpcId")}
    for key in ("description", "beginText", "endText"):
        out[key] = {lang: string(q.get(key, {}).get(lang, ""), 4096) for lang in ("fr", "en")}
    for key in ("prerequisitesAll", "prerequisitesAny"):
        out[key] = [string(i) for i in rows(q.get(key, []))]
    xp = q.get("xp") or {}
    out["xp"] = {"job": string(xp.get("job", "")), "amount": number(xp.get("amount", 0))}
    out["money"] = number(q.get("money", 0))
    out["rewards"] = items(q.get("rewards", []))
    out["objectives"] = []
    for obj in normalize_objectives(rows(q.get("objectives", []))):
        target = obj["target"]
        kind = string(obj["type"]).upper()
        data = {}
        if kind in ("TALK", "ITEM"):
            data["npcId"] = string(target.get("npcId") or "")
        if kind == "ITEM":
            data["items"] = items(target.get("items", []))
        if kind == "LOCATION":
            data["coord"] = string(target.get("coord", ""))
        out["objectives"].append({"id": string(obj["id"]), "type": kind, "target": data,
                                  "description": string(obj.get("description", ""), 512),
                                  "validation": "ADMIN" if kind in ("CONSTRUCTION", "RP") else "AUTO"})
    impl = normalize_implementation(q.get("implementation"))
    out["implementation"] = {"status": impl["status"], "summary": string(impl["summary"], 4096),
                             "tasks": [{k: string(t.get(k) or "", 1024) for k in
                                        ("id", "type", "label", "notes", "status", "objectiveId")}
                                       for t in rows(impl["tasks"], 64)]}
    return out


def parse_project(data):
    doc = {"title": string(data["title"]), "notes": string(data.get("notes", ""), 8192),
           "quests": [parse_quest(q) for q in rows(data.get("quests", []), 16)]}
    require(doc["title"], "Donne un nom au dossier.")
    for key in ("related", "npcs", "shops", "routes", "inns", "halls"):
        doc[key] = list(dict.fromkeys(string(x, 255) for x in rows(data.get(key, [])) if string(x, 255)))
    doc["tasks"] = [{"label": string(t["label"], 512), "done": t.get("done") is True,
                     "kind": string(t.get("kind", "BUILD"))} for t in rows(data.get("tasks", []), 80)]
    return doc


def dependencies(q):
    return [x for x in [q.get("parentId"), *(q.get("prerequisitesAll") or []),
                        *(q.get("prerequisitesAny") or [])] if x]


def accessible(graph):
    # A cycle through an optional branch is legal if another branch opens it.
    reached = set()
    while True:
        before = len(reached)
        for key, q in graph.items():
            required = [q.get("parentId"), *(q.get("prerequisitesAll") or [])]
            choices = q.get("prerequisitesAny")
            if all(not x or x in reached for x in required) and (not choices or reached.intersection(choices)):
                reached.add(key)
        if len(reached) == before:
            return reached


def inspect(doc, live, profiles, stores):
    errors, warnings, probes = [], [], []
    needed, registry = Counter(), set()
    people = set(doc["npcs"])
    graph = {**live, **{q["questId"]: q for q in doc["quests"]}}
    reached = accessible(graph)
    occupied = {key.lower() for key in live}
    for ref in doc["related"]:
        if ref not in live:
            errors.append(f"Quête liée introuvable · {ref}")
    for q in doc["quests"]:
        key = q["questId"]
        label = q["name"] or key or "Quête sans titre"
        def issue(text):
            errors.append(f"{label} · {text}")
        if not ID.fullmatch(key) or key.lower() in (".", "..", "list", "create", "studio", "all_player_states") or key.lower() in occupied:
            issue("Identifiant vide, invalide ou déjà utilisé.")
        occupied.add(key.lower())
        if any(id_ == key for id_ in dependencies(q)):
            issue("Une quête ne peut pas être son propre prérequis.")
        if not q["name"] or not q["description"]["fr"]:
            issue("Renseigne le titre et la description française.")
        if q["category"] not in ("Main", "Secondary", "Tertiary", "FullRP", "SemiRP") or q["type"] not in ("Solo", "Multi", "Hybrid"):
            issue("Catégorie ou type invalide.")
        if not q["startNpcId"] or not q["completionNpcId"]:
            issue("Choisis un donneur et un PNJ de fin.")
        people.update([q["startNpcId"], q["completionNpcId"]])
        missing = [d for d in dependencies(q) if d not in graph]
        if missing:
            issue("Prérequis inconnu · " + ", ".join(missing))
        elif key not in reached:
            issue("Cycle ou chaîne de prérequis inaccessible.")
        if q["xp"]["amount"] and not q["xp"]["job"]:
            issue("Métier de la récompense manquant.")
        if any(o["type"]=="ITEM" and sum(i["count"] for i in o["target"]["items"]) > 2304 for o in q["objectives"]):
            issue("Livraison trop lourde pour un inventaire de 36 piles. Sépare les remises.")
        if not q["objectives"]:
            issue("Ajoute un objectif.")
        ids = set()
        for i, obj in enumerate(q["objectives"], 1):
            t, kind = obj["target"], obj["type"]
            if not obj["id"] or obj["id"] in ids:
                issue(f"Objectif {i} · identifiant manquant ou répété.")
            ids.add(obj["id"])
            if kind not in ("ITEM", "TALK", "LOCATION", "RP", "CONSTRUCTION"):
                issue(f"Type non pris en charge · {kind}")
            if kind in ("TALK", "ITEM"):
                if not t["npcId"]:
                    issue(f"Objectif {i} · choisis le destinataire.")
                people.add(t["npcId"])
            if kind in ("RP", "CONSTRUCTION") and not obj["description"]:
                issue(f"Écris la consigne de l’objectif {i}.")
            if kind == "LOCATION" and not valid_pos(t["coord"]):
                issue(f"Objectif {i} · coordonnées X Y Z attendues.")
            if kind == "ITEM":
                if not t["items"]:
                    issue(f"Ajoute les objets de la livraison {i}.")
                for row in t["items"]:
                    needed[row["itemId"]] += row["count"]
        for row in q["rewards"] + [r for o in q["objectives"] for r in o["target"].get("items", [])]:
            if not ITEM.fullmatch(row["itemId"]) or not row["count"] or row["itemId"] == "minecraft:air":
                issue("Objet ou quantité invalide · " + row["itemId"])
            registry.add(row["itemId"])
        if q["implementation"]["status"] == "BLOCKED":
            issue("Implémentation bloquée.")
        for task in q["implementation"]["tasks"]:
            if task["status"] != "DONE":
                issue("Tâche à terminer · " + task["label"])
    if not any(doc[k] for k in ("quests","related","npcs","shops","routes","inns","halls")):
        errors.append("Ajoute au moins une quête ou un élément du monde.")
    for task in doc["tasks"]:
        if not task["done"] or not task["label"]:
            errors.append("À terminer · " + (task["label"] or "tâche sans titre"))
    for ref in sorted(people - {""}):
        p = profiles.get(ref)
        if not p or not p["enabled"]:
            errors.append(f"PNJ absent, archivé ou sous contrôle joueur · {ref}")
        elif not p["spawns"]:
            errors.append(f"{p['name']} · aucune apparition active.")
        else:
            probes.append({"kind":"npc", "id":ref, "name":p["name"], "spawns":p["spawns"],
                           "shop":p.get("shop_id") or "", "lore":p.get("character_id") or ""})
    supplies = []
    for ref in doc["shops"]:
        shop = stores.get(ref)
        if not shop or not shop["active"] or not shop["offers"]:
            errors.append("Boutique absente, fermée ou vide · " + (shop or {}).get("name", ref))
            continue
        probes.append({"kind":"shop", "id":ref, "name":shop["name"], "version":shop["revision"]})
        for row in shop["offers"]:
            item = row["item_id"]
            registry.add(item)
            if row["missing"]:
                errors.append(f"{shop['name']} · {item} · {row['missing']}")
            lot = row["lot"]
            lots = (needed[item] + lot - 1) // lot
            if row["price"] and lots:
                supplies.append({"item":item, "count":needed[item], "shop":shop["name"], "lots":lots,
                                 "lot":lot, "unit":str(row["price"]), "shopId":ref,
                                 "cost":str(lots * lot * row["price"]), "stock":row["stock"],
                                 "enough":row["stock"] is None or row["stock"] >= lots * lot})
    for item in needed:
        if not any(s["item"] == item and s["enough"] for s in supplies):
            warnings.append(f"{item} × {needed[item]} · prévois une autre source ou vérifie le stock.")
    for kind in ("routes", "inns", "halls"):
        for ref in doc[kind]:
            if kind == "halls" and not valid_pos(ref):
                errors.append("Hall · indique X Y Z.")
            else:
                probes.append({"kind":kind[:-1], "id":ref})
    probes.extend({"kind":"item", "id":x} for x in sorted(registry))
    if len(probes) + len(doc["quests"]) > 256:
        errors.append("Plus de 256 contrôles. Sépare les aventures.")
    return {"errors":errors, "warnings":warnings, "probes":probes, "supplies":supplies}


def valid_pos(text):
    match = XYZ.fullmatch(text)
    return bool(match and all(abs(int(n)) <= 30000000 for n in match.groups()))


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def current_ack(report, check, now=None):
    if not report or report.get("token") != check["token"]:
        return False
    return (time.time() if now is None else now) - report["time"] <= TTL


def transition(stage, dest, check, report, tested):
    if dest == "ARCHIVED" and stage != "ARCHIVED":
        return
    require(stage not in ("OPEN","ARCHIVED") and STEPS[STEPS.index(stage)+1] == dest,
            "Étape incorrecte. Recharge le dossier.")
    if dest in ("READY","OPEN"):
        require(not check["errors"], "Résous les blocages avant de continuer.")
        require(current_ack(report, check) and all(r["state"] == "ok" for r in report["results"]),
                "Contrôle Minecraft complet requis depuis moins de 30 minutes.")
        require(tested, "Confirme le test du parcours avant ouverture.")
