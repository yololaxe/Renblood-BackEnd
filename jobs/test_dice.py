import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from jobs.dice import DiceError, DiceStream, Viewer, make_event, public_event, visible_to_web


class SharedDiceTests(unittest.TestCase):
    def setUp(self):
        self.target = str(uuid4())
        self.admin = Viewer("staging", "staff", None)
        self.other = Viewer("production", "other", str(uuid4()))
        self.player = Viewer("production", "player", self.target)
        self.resolve = lambda _: SimpleNamespace(id_minecraft=self.target, pseudo_minecraft="Test")

    def roll(self, **data):
        return make_event({"min": 10, "max": 10, **data}, self.admin, self.resolve, lambda *_: 3)

    def test_private_roll_filters_by_uuid_across_environments(self):
        event = {**self.roll(scope="PLAYER", player_id="player", attribute="charisma", mod=999), "seq": 1}
        self.assertEqual(event["value"], 13)
        self.assertTrue(visible_to_web(event, self.admin))
        self.assertTrue(visible_to_web(event, self.player))
        self.assertFalse(visible_to_web(event, self.other))
        self.assertFalse(visible_to_web(event, None))
        self.assertFalse(visible_to_web(event, Viewer("production", "staff", None)))
        self.assertNotIn("target", public_event(event))
        self.assertNotIn("issuer_uid", public_event(event))
        self.assertFalse(visible_to_web(event, Viewer("production", "player", self.target, 1)))

    def test_public_roll_and_minecraft_recipient_filter(self):
        common = {**self.roll(), "seq": 1}
        private = {**self.roll(scope="PLAYER", player_id="player"), "seq": 2}
        self.assertTrue(visible_to_web(common, None))
        stream = DiceStream(None)
        with patch.object(stream, "read", return_value=(2, [common, private])):
            self.assertEqual(len(stream.game_feed(0, {self.target})["events"]), 2)
            self.assertEqual(len(stream.game_feed(0, {self.other.minecraft})["events"]), 1)

    def test_unlinked_or_invalid_target_never_becomes_public(self):
        for data in ({"scope": "PLAYER"}, {"scope": "BAD"}, {"scope": "ALL", "player_id": "x"}, {"scope": "PLAYER", "player_id": "x", "attribute": "not-stat"}):
            with self.assertRaises(DiceError):
                self.roll(**data)
        with self.assertRaisesRegex(DiceError, "TARGET_UNLINKED"):
            make_event({"scope": "PLAYER", "player_id": "x"}, self.admin, lambda _: SimpleNamespace(id_minecraft=""), lambda *_: 0)

    def test_cursor_skips_stale_events_and_new_listeners_get_no_replay(self):
        from unittest.mock import Mock
        collection = Mock()
        common = {**self.roll(), "seq": 1, "created": 50}
        recent = {**self.roll(), "seq": 2, "created": 190}
        collection.find_one.return_value = {"sequence": 2, "events": [common, recent]}
        stream = DiceStream(collection, clock=lambda: 200)
        self.assertEqual(stream.read(None), (2, []))
        self.assertEqual(stream.read(0), (2, [recent]))
        self.assertEqual(stream.read(2), (2, []))
        self.assertEqual(collection.find_one.call_count, 1)


    def test_minecraft_endpoint_requires_server_auth_and_proof_for_targeted_results(self):
        from django.test import override_settings
        from django.urls import resolve
        from rest_framework.test import APIRequestFactory
        from unittest.mock import Mock
        endpoint = resolve("/stats/dice/minecraft/").func
        body = {"cursor": 1, "players": [self.target]}
        factory = APIRequestFactory()
        with override_settings(API_KEY_RENBLOOD="test-key"), patch("jobs.viewsets.dice_viewset.get_stream") as stream, patch("jobs.viewsets.dice_viewset.private_feed_allowed", return_value=False) as proof:
            stream.return_value.game_feed.return_value = {"cursor": 1, "events": []}
            self.assertEqual(endpoint(factory.post("/", body, format="json")).status_code, 403)
            request = lambda: factory.post("/", body, format="json", HTTP_AUTHORIZATION="Bearer test-key")
            self.assertEqual(endpoint(request()).status_code, 200)
            stream.return_value.game_feed.assert_called_with(1, set())
            proof.return_value=True
            self.assertEqual(endpoint(request()).status_code, 200)
            stream.return_value.game_feed.assert_called_with(1, {self.target})
