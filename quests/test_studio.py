from unittest import TestCase
from .studio import parse_project, inspect, transition, accessible, current_ack
from .contracts import serialize_objective
import time


class StudioTest(TestCase):
    def setUp(self):
        self.data = parse_project({"title":"Test","quests":[{
            "questId":"test","name":"Vivres","startNpcId":"n","completionNpcId":"n",
            "type":"Solo","category":"Main","description":{"fr":"Pour le village"},
            "objectives":[{"type":"ITEM","target":{"npcId":"n","items":[{"itemId":"minecraft:bread","count":3}]}}]
        }]})
        self.people = {"n":{"name":"Carl","enabled":True,"spawns":[{"spawn_id":"s"}]}}

    def test_supply(self):
        self.data["shops"] = ["a"]
        report = inspect(self.data,{},self.people,{"a":{"name":"V","revision":1,"active":True,
            "offers":[{"item_id":"minecraft:bread","stock":3,"price":5,"lot":2,"missing":""}]}})
        self.assertEqual(report["errors"],[])
        self.assertFalse(report["supplies"][0]["enough"])
        self.assertEqual(report["supplies"][0]["cost"],"20")
        self.assertTrue(report["warnings"])

    def test_missing(self):
        self.data["quests"][0]["objectives"][0]["target"]["npcId"]=""
        self.people["n"]["spawns"]=[]
        self.data["shops"]=["gone"]
        self.assertEqual(len(inspect(self.data,{},self.people,{})["errors"]),3)

    def test_cycles_and_optional_exit(self):
        graph={"a":{"parentId":"b"},"b":{"prerequisitesAny":["a"]}}
        self.assertFalse(accessible(graph))
        graph["b"]["prerequisitesAny"].append("c")
        graph["c"]={}
        self.assertEqual(accessible(graph),set(graph))

    def test_invalid_money(self):
        self.data["quests"][0]["money"]=True
        with self.assertRaises(ValueError):
            parse_project(self.data)

    def test_coordinate_compatibility(self):
        self.assertEqual(serialize_objective({"target":{"coord":"-5 3 2"}})["coord"],"-5 3 2")

    def test_publication_requires_current_check_and_test(self):
        check={"token":"one","errors":[]}
        ack={"token":"one","results":[{"state":"ok"}],"time":time.time()}
        transition("READY","OPEN",check,ack,True)
        for stage,report,tested in [("TEST",ack,True),("READY",None,True),("READY",ack,False),
                ("READY",{**ack,"results":[{"state":"unloaded"}]},True),("READY",{**ack,"token":"old"},True)]:
            with self.assertRaises(ValueError):
                transition(stage,"OPEN",check,report,tested)
        self.assertFalse(current_ack(ack,check,ack["time"]+1801))
        with self.assertRaises(ValueError):
            transition("READY","OPEN",{**check,"errors":["stock"]},ack,True)

    def test_reserved_url_and_self_reference(self):
        self.data["quests"][0].update(questId="studio", prerequisitesAny=["studio","existing"])
        self.assertEqual(len(inspect(self.data,{"existing":{}},self.people,{})["errors"]),2)
