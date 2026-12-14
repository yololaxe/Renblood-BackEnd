"""Private preparation documents, separate from the public quest catalogue."""
import json
import logging
import time
from functools import wraps
from types import SimpleNamespace
from uuid import uuid4

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from pymongo.errors import DuplicateKeyError
from characters.views import directory
from economy.npc_services import NpcShops
from utils.decorators import admin_required, minecraft_admin_or_firebase_admin_required, _has_server_api_key
from . import studio as rules

logger = logging.getLogger(__name__)


class Conflict(Exception):
    pass


def endpoint(view):
    @wraps(view)
    def run(request, *args, **kwargs):
        try:
            if len(request.body) > 400000:
                raise ValueError("Dossier trop volumineux.")
            body = json.loads(request.body or b"{}")
            rules.require(isinstance(body, dict), "Objet JSON attendu.")
            result = view(request, directory(), body, *args, **kwargs)
            response = JsonResponse(result)
        except (Conflict, DuplicateKeyError):
            response = JsonResponse({"message":"Version modifiée ou identifiant déjà utilisé. Recharge le dossier."}, status=409)
        except ValueError as exc:
            response = JsonResponse({"message":str(exc)}, status=400)
        except (KeyError, TypeError, AttributeError, RecursionError):
            response = JsonResponse({"message":"Champs incomplets ou structure invalide."}, status=400)
        except Exception:
            logger.exception("Atelier indisponible")
            response = JsonResponse({"message":"Atelier indisponible. Recharge avant toute nouvelle publication."}, status=503)
        response["Cache-Control"] = "private, no-store"
        return response
    return run


def profiles(service, ids=None):
    query = {} if ids is None else {"npc_id":{"$in":list(ids)}}
    people = {n["npc_id"]:n for n in service.db.npcs.find(query, {
        "_id":0, "npc_id":1, "type":1, "name":1, "enabled":1, "region":1, "shop_id":1})}
    links = service.public_links(people)
    for key, p in people.items():
        p.update(links.get(key, {}))
        p["enabled"] = p.get("enabled", True) and not p.get("archived") and not p.get("automatic_spawn_blocked")
        p["spawns"] = []
    for spawn in service.db.npc_spawns.find({"npc_id":{"$in":list(people)}, "active":True, "spawn_rule":{"$in":["STATIC","ADMIN"]}},
                                             {"_id":0,"npc_id":1,"spawn_id":1,"world":1,"x":1,"y":1,"z":1}).sort("spawn_id",1):
        people[spawn["npc_id"]]["spawns"].append(spawn)
    return people


def prices(db, ids):
    # No catalogue(), offer registration, market refresh or restock during checks.
    stores = {}
    quotes = {}
    service = NpcShops(SimpleNamespace(db=db))
    stock = {(e["business_id"],e["offer_id"]):e.get("stock") for e in db.economy_offers.find(
        {"business_id":{"$in":["npcshop:"+key for key in ids]}}, {"business_id":1,"offer_id":1,"stock":1})}
    cities = {c["id"] for c in db.market_cities.find({"active":True},{"id":1})}
    for shop in db.npc_shops.find({"_id":{"$in":ids}}):
        key = shop["_id"]
        city = shop.get("city_id")
        if city and city not in cities:
            continue
        if city not in quotes:
            quotes[city] = {r["item_id"]:r["price"] for r in service.metadata(city, refresh=False)["references"]}
        entries = []
        for o in shop["offers"]:
            auto = o["automatic"]
            rate = quotes[city].get(o["item_id"])
            buy = int((rate if auto else o["buy_price"]) or 0) if o["buy_enabled"] else 0
            problem = ""
            if auto and not rate:
                problem = "Référence ou cours manquant."
            elif (o["buy_enabled"] and not buy) or (o["sell_enabled"] and not auto and not int(o["sell_price"])):
                problem = "Prix manuel à définir."
            entries.append({"item_id":o["item_id"], "lot":o["lot"], "price":buy, "missing":problem,
                            "stock":stock.get(("npcshop:"+key,o["id"]),o["stock"])})
        stores[key] = {"name":shop["name"],"revision":shop["revision"],"active":shop["active"],"offers":entries}
    return stores


def diagnose(service, row):
    doc = row["data"]
    live = {q["questId"]:q for q in service.db.quests.find({}, {
        "_id":0, "questId":1, "parentId":1, "prerequisitesAll":1, "prerequisitesAny":1})}
    opened = row.get("published", False)
    if opened:
        for q in doc["quests"]:
            live.pop(q["questId"], None)
    people = set(doc["npcs"])
    for q in doc["quests"]:
        people.update([q["startNpcId"], q["completionNpcId"]])
        people.update(o["target"].get("npcId","") for o in q["objectives"])
    found = profiles(service, people)
    # A hybrid profile's catalogue is a dependency even when not picked manually.
    attached = {n["shop_id"] for n in found.values() if n.get("shop_id")}
    doc = {**doc, "shops":list(dict.fromkeys([*doc["shops"], *sorted(attached)]))}
    stores = prices(service.db, doc["shops"]) if doc["shops"] else {}
    check = rules.inspect(doc, live, found, stores)
    if opened:
        check["probes"].extend({"kind":"quest","id":q["questId"]} for q in doc["quests"])
    check["token"] = rules.digest([row["_id"], doc, check["probes"], opened])
    check["current"] = rules.current_ack(row.get("report"), check)
    return check


def load(service, code):
    row = service.db.adventure_studio.find_one({"_id":code})
    rules.require(row, "Dossier inconnu.")
    return row


def detail(service, row):
    return {**row, "check":diagnose(service,row)}


@csrf_exempt
@admin_required
@endpoint
def index(request, service, body):
    rules.require(request.method == "GET", "Lecture uniquement.")
    db = service.db
    return {"projects":list(db.adventure_studio.find({}, {
                "data.title":1,"stage":1,"updated":1,"revision":1}).sort("updated",-1)),
            "npcs":list(profiles(service).values()),
            "shops":list(db.npc_shops.find({}, {"_id":0,"id":1,"name":1,"active":1})),
            "quests":list(db.quests.find({}, {"_id":0,"name":1,"questId":1})),
            "items":list(db.market_item_references.find({"enabled":True},
                {"_id":0,"item_id":1,"display_name":1}).limit(2000))}


def publish(db, row, session):
    # Never replace an existing quest, including one whose definition was removed
    # while historical players still have progress or a receipt.
    for q in row["data"]["quests"]:
        key = q["questId"]
        if (db.quests.find_one({"questId":key}, session=session)
                or db.player_quest_states.find_one({"quest_id":key}, session=session)
                or db.economy_quest_completions.find_one({"quest_id":key}, session=session)):
            raise Conflict()
        npc = db.npcs.find_one({"npc_id":q["startNpcId"]},session=session)
        rules.require(npc, "Donneur introuvable.")
        public = {**q,"npc":q["startNpcId"],"npcId":q["startNpcId"],"npcName":npc["name"],
                  "parentId":q["parentId"] or None,
                  "implementation":{"status":"DONE","summary":"","tasks":[]}}
        db.quests.insert_one({"_id":"studio:"+key.lower(), **public},session=session)
        affected = {q["startNpcId"], q["completionNpcId"]}
        affected.update(o["target"].get("npcId") for o in q["objectives"])
        for ref in sorted(affected - {None, ""}):
            db.character_identity_outbox.insert_one({"_id":str(uuid4()), "npc_id":ref, "sent":False,
                                                       "created_at":row["updated"]}, session=session)


@csrf_exempt
@admin_required
@endpoint
def project(request, service, body, code):
    rules.require(request.method in ("GET","POST"), "Méthode invalide.")
    if request.method == "GET":
        return detail(service, load(service,code))
    db = service.db
    action = body["action"]
    if code == "new":
        rules.require(action == "save", "Crée le dossier avant de changer d’étape.")
        old = {"_id":uuid4().hex[:12],"revision":0,"stage":"DRAFT"}
    else:
        old = load(service,code)
        if old["revision"] != body.get("revision"):
            raise Conflict()
    row = {**old, "updated":time.time(), "revision":old["revision"]+1, "author":str(request.admin_user.id)}
    if action == "save":
        rules.require(old["stage"] not in ("OPEN","ARCHIVED"), "Dossier figé. Crée une copie.")
        row["data"] = rules.parse_project(body["data"])
        if row["data"] != old.get("data"):
            row.pop("report",None)
            row.pop("tested",None)
            if row["stage"] == "READY":
                row["stage"] = "TEST"
    else:
        rules.require(action == "advance", "Action inconnue.")
        dest = body["stage"]
        tested = body.get("tested") is True if dest == "READY" else old.get("tested")
        rules.transition(old["stage"],dest,diagnose(service, old),old.get("report"),tested)
        row.update(stage=dest, tested=tested)
        if dest == "OPEN":
            row.update(published=True, report=None)
    def write(session):
        if not old["revision"]:
            db.adventure_studio.insert_one(row,session=session)
        elif not db.adventure_studio.replace_one({"_id":old["_id"],"revision":old["revision"]},row,session=session).matched_count:
            raise Conflict()
        if action == "advance" and row["stage"] == "OPEN":
            publish(db,row,session)
        db.adventure_history.insert_one({"code":row["_id"],"revision":row["revision"],"stage":row["stage"],
                                          "by":row["author"],"at":row["updated"],"action":action},session=session)
    with db.client.start_session() as session:
        session.with_transaction(write)
    return detail(service,row)


@csrf_exempt
@minecraft_admin_or_firebase_admin_required
@endpoint
def field(request, service, body, code):
    # Only game-server credentials can attest the actual world. No draft notes.
    if not _has_server_api_key(request):
        raise ValueError("Serveur Minecraft requis.")
    row = load(service,code)
    rules.require(row["stage"] not in ("DRAFT","ARCHIVED"), "Passe le dossier à l’installation.")
    check = diagnose(service,row)
    probes = check["probes"]
    rules.require(len(probes)<=256, "Dossier trop volumineux.")
    if request.method == "POST" and body.get("action") == "read":
        return {"token":check["token"],"revision":row["revision"],"title":row["data"]["title"],"probes":probes,
                "preview": [{k:v for k,v in q.items() if k != "implementation"} for q in row["data"]["quests"]]}
    rules.require(request.method=="POST", "Méthode incorrecte.")
    if check["token"] != body["token"] or row["revision"] != body["revision"]:
        raise Conflict()
    instance = rules.string(body["instance"],64)
    results = rules.rows(body["results"],256)
    rules.require(instance and len(results)==len(probes), "Rapport incomplet.")
    previous = row.get("report")
    reuse = check["current"] and previous["instance"] == instance
    now = time.time()
    records = []
    for i, result in enumerate(results):
        state = result["state"]
        rules.require(state in ("ok","error","unloaded","unknown"), "Résultat inconnu.")
        value = {"state":state, "message":rules.string(result["message"],512), "at":now}
        # A shop has no authoritative saved coordinates. Preserve a recent
        # observation on the same server when moving on to a distant town.
        if reuse and (state == "unloaded" or (state == "unknown" and probes[i]["kind"] == "shop")):
            prior = previous["results"][i]
            if prior["state"] == "ok" and now-prior["at"] <= rules.TTL:
                value = {**prior,"cached":True}
        records.append(value)
    report = {"time":min((r["at"] for r in records),default=now),"results":records,
              "instance":instance, "token":check["token"]}
    if not service.db.adventure_studio.update_one({"_id":code,"revision":row["revision"]},
            {"$set":{"report":report},"$inc":{"revision":1}}).matched_count:
        raise Conflict()
    return {"ok":sum(r["state"]=="ok" for r in records), "total":len(records)}
