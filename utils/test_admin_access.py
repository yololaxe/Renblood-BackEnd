import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory

from economy import views as economy
from game_sessions.viewsets.future_viewset import FutureViewSet
from markets.permissions import HasMinecraftApiKey
from players import onboarding
from RenbloodBackEnd.consumers import DiceConsumer
from utils.decorators import (admin_required, minecraft_admin_or_firebase_admin_required,
                              minecraft_api_key_or_firebase_admin_required, player_or_admin_required)


def success(request, **kwargs):
    return JsonResponse({"ok": True})


@override_settings(ADMIN_MFA_MODE="required", API_KEY_RENBLOOD="game-key")
class AdminAccessTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.token = {"uid": "me", "firebase": {"sign_in_provider": "google.com"}}
        self.actor = SimpleNamespace(id="me", rank="Admin")
        for target, result in [("firebase_admin.auth.verify_id_token", self.token),
                               ("players.models.Player.objects.get", self.actor)]:
            p = patch(target, return_value=result)
            p.start()
            self.addCleanup(p.stop)

    def verify(self):
        self.token["firebase"]["sign_in_second_factor"] = "totp"

    def web(self, **headers):
        return self.factory.get("/", HTTP_AUTHORIZATION="Bearer signed-test", **headers)

    def test_web_admin_and_hybrid_endpoints_use_firebase(self):
        for decorator in (admin_required, minecraft_admin_or_firebase_admin_required,
                          minecraft_api_key_or_firebase_admin_required):
            with self.subTest(decorator=decorator.__name__):
                self.token["firebase"].pop("sign_in_second_factor", None)
                handler = decorator(success)
                self.assertEqual(handler(self.web()).status_code, 403)
                self.verify()
                self.assertEqual(handler(self.web()).status_code, 200)
                self.actor.rank = "Citoyen"
                self.assertEqual(handler(self.web()).status_code, 403)
                self.actor.rank = "Admin"

    def test_legacy_web_header_cannot_override_a_signed_session(self):
        request = self.web(HTTP_X_API_KEY="game-key", HTTP_X_MINECRAFT_UUID="player")
        self.assertFalse(HasMinecraftApiKey().has_permission(request, None))
        self.assertEqual(minecraft_api_key_or_firebase_admin_required(success)(request).status_code, 403)
        self.assertEqual(minecraft_admin_or_firebase_admin_required(success)(request).status_code, 403)
        self.verify()
        self.assertEqual(minecraft_admin_or_firebase_admin_required(success)(request).status_code, 200)

    def test_minecraft_keeps_both_key_formats(self):
        for headers in [{"HTTP_AUTHORIZATION": "Bearer game-key"}, {"HTTP_X_API_KEY": "game-key"}]:
            request = self.factory.get("/", HTTP_X_MINECRAFT_UUID="player", **headers)
            self.assertTrue(HasMinecraftApiKey().has_permission(request, None))
            self.assertEqual(minecraft_admin_or_firebase_admin_required(success)(request).status_code, 200)

    def test_personal_profile_stays_available(self):
        endpoint = player_or_admin_required(success)
        self.assertEqual(endpoint(self.web(), player_id="me").status_code, 200)
        self.assertEqual(endpoint(self.web(), player_id="someone").status_code, 403)
        self.verify()
        self.assertEqual(endpoint(self.web(), player_id="someone").status_code, 200)

    def test_sensitive_economy_actions_return_a_specific_reason(self):
        with patch("economy.views.get_bank") as bank:
            for response in (economy.admin_desk(self.web(), "overview"),
                             economy.support_receipt(self.web(), "receipt")):
                self.assertEqual(response.status_code, 403)
                self.assertEqual(json.loads(response.content)["code"], "MFA_REQUIRED")
            bank.assert_not_called()
            self.actor.rank = "Moderateur"
            bank.return_value.operations.find_one.return_value = None
            self.assertEqual(economy.support_receipt(self.web(), "receipt").status_code, 404)

    @patch("players.onboarding.get_bank")
    def test_registration_settings(self, bank):
        bank.return_value.db.players.find_one.return_value = {"rank": "Admin"}
        with patch.object(onboarding.Profiles, "settings", return_value={}) as settings:
            self.assertEqual(onboarding.settings_view(self.web()).status_code, 403)
            settings.assert_not_called()
            self.verify()
            self.assertEqual(onboarding.settings_view(self.web()).status_code, 200)

    def test_session_staff_overview(self):
        view = FutureViewSet.as_view({"get": "players_with_futures"})
        self.assertEqual(view(self.web()).status_code, 403)
        self.verify()
        # Missing session parameter is now handled by the view itself.
        self.assertEqual(view(self.web()).status_code, 400)
        self.actor.rank = "Citoyen"
        self.assertEqual(view(self.web()).status_code, 403)

    def test_own_future_and_cross_account_access(self):
        view = FutureViewSet.as_view({"get": "retrieve"})
        with patch("rest_framework.generics.get_object_or_404", return_value=SimpleNamespace(player_id="me")) as get, \
                patch.object(FutureViewSet, "get_serializer", return_value=Mock(data={"ok": True})):
            self.assertEqual(view(self.web(), pk="x").status_code, 200)
            get.return_value.player_id = "someone"
            self.assertEqual(view(self.web(), pk="x").status_code, 403)
            self.verify()
            self.assertEqual(view(self.web(), pk="x").status_code, 200)

    def test_future_creation_is_personal(self):
        post = APIRequestFactory().post("/", {"player": "someone", "session": "s"}, format="json",
                                       HTTP_AUTHORIZATION="Bearer signed-test")
        with patch("game_sessions.viewsets.future_viewset.get_object_or_404") as fetch:
            self.assertEqual(FutureViewSet.as_view({"post": "add_future"})(post).status_code, 403)
            fetch.assert_not_called()

    async def test_dice_spectators_and_unverified_admins_cannot_roll(self):
        consumer = DiceConsumer()
        consumer.channel_layer = AsyncMock()
        consumer.send_json = AsyncMock()
        message = {"type": "roll", "min": 5, "max": 5, "mod": 2, "value": 500}
        await consumer.receive(json.dumps(message))
        consumer.send_json.assert_awaited_with({"type": "dice_error", "code": "AUTH_REQUIRED"})
        message["token"] = "signed-test"
        await consumer.receive(json.dumps(message))
        consumer.send_json.assert_awaited_with({"type": "dice_error", "code": "MFA_REQUIRED"})
        self.verify()
        self.actor.rank = "Citoyen"
        await consumer.receive(json.dumps(message))
        consumer.send_json.assert_awaited_with({"type": "dice_error", "code": "ADMIN_REQUIRED"})
        self.actor.rank = "Admin"
        await consumer.receive(json.dumps({**message, "min": 50}))
        consumer.channel_layer.group_send.assert_not_awaited()
        from jobs.dice import make_event
        async def fake_publish(data, viewer):
            return {**make_event(data, viewer, lambda _: None, lambda *_: 0), "seq": 1}
        with patch("RenbloodBackEnd.consumers.publish", side_effect=fake_publish) as publish:
            await consumer.receive(json.dumps(message))
            publish.assert_awaited_once()
            self.assertEqual(consumer.send_json.call_args.args[0]["value"], 7)

    def test_staff_writes_and_dice_require_verified_admin(self):
        from django.urls import resolve
        for path, method, data in [
            ("/stats/globals/next-season/", "post", {}),
            ("/stats/globals/update-flags/", "patch", {}),
            ("/stats/nodes/", "post", {}),
            ("/stats/dice/roll/", "post", {"min": 1}),
            ("/players/stats/me/add_bonus/", "post", {"type": "Admin", "count": 5}),
            ("/players/stats/other/initialize_stats_bonus/", "post", {}),
        ]:
            with self.subTest(path=path):
                match = resolve(path)
                request = getattr(APIRequestFactory(), method)(path, data, format="json", HTTP_AUTHORIZATION="Bearer signed-test")
                self.assertEqual(match.func(request, **match.kwargs).status_code, 403)

    def test_shared_dice_http_only_broadcasts_a_server_roll(self):
        from jobs.viewsets.dice_viewset import DiceViewSet
        self.verify()
        view = DiceViewSet.as_view({"post": "roll"})
        def roll(data):
            return view(APIRequestFactory().post("/", data, format="json", HTTP_AUTHORIZATION="Bearer signed-test"))
        from jobs.dice import make_event
        def fake_publish(data, viewer):
            return {**make_event(data, viewer, lambda _: None, lambda *_: 0), "seq": 1}
        with patch("jobs.viewsets.dice_viewset.publish_roll", side_effect=fake_publish) as publish:
            self.assertEqual(roll({"min": 12, "max": 8}).status_code, 400)
            self.assertEqual(roll({"min": 8, "max": 8, "value": 21}).data["result"], 8)
            self.assertEqual(publish.call_count, 2)

    def test_unverified_admin_retains_own_character_and_read_only_seasons(self):
        from utils.permissions import PlayerStatsAccess, AdminWriteAccess
        self.assertTrue(AdminWriteAccess().has_permission(self.factory.get("/"), None))
        access = PlayerStatsAccess()
        view = SimpleNamespace(action="initialize_stats_bonus", kwargs={"pk": "me"})
        self.assertTrue(access.has_permission(self.web(), view))
        view.action = "add_bonus"
        request = self.web()
        request.data = {"type": "COMP", "count": 5}
        self.assertTrue(access.has_permission(request, view))
        request.data["type"] = "Admin"
        self.assertFalse(access.has_permission(request, view))

    @override_settings(CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}})
    async def test_only_the_shared_total_reaches_spectators(self):
        from asgiref.testing import ApplicationCommunicator
        from channels.routing import URLRouter
        from RenbloodBackEnd.routing import websocket_urlpatterns
        from jobs.dice import make_event
        events = []
        async def fake_snapshot(after):
            return len(events), [event for event in events if after is not None and event["seq"] > after]
        async def fake_publish(data, viewer):
            event = {**make_event(data, viewer, lambda _: None, lambda *_: 0), "seq": len(events)+1}
            events.append(event)
            return event
        router = URLRouter(websocket_urlpatterns)
        clients = [ApplicationCommunicator(router, {"type": "websocket", "path": "/ws/dice/"}) for _ in range(2)]
        admin, spectator = clients
        with patch("RenbloodBackEnd.consumers.snapshot", side_effect=fake_snapshot), patch("RenbloodBackEnd.consumers.publish", side_effect=fake_publish):
            try:
                for client in clients:
                    await client.send_input({"type": "websocket.connect"})
                    self.assertEqual((await client.receive_output())["type"], "websocket.accept")
                    self.assertEqual(json.loads((await client.receive_output())["text"])["type"], "dice_ready")
                roll = {"type": "websocket.receive", "text": json.dumps({"type": "roll", "token": "demo", "min": 6, "max": 6})}
                await admin.send_input(roll)
                self.assertEqual(json.loads((await admin.receive_output())["text"])["code"], "MFA_REQUIRED")
                self.verify()
                await admin.send_input(roll)
                first = json.loads((await admin.receive_output())["text"])
                second = json.loads((await spectator.receive_output(timeout=3))["text"])
                self.assertEqual(first, second)
                self.assertEqual(first["value"], 6)
                self.assertEqual(first["scope"], "ALL")
                self.assertNotIn("issuer_uid", second)
            finally:
                for client in clients:
                    await client.send_input({"type": "websocket.disconnect", "code": 1000})
                    await client.wait()
