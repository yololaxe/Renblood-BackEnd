from unittest.mock import Mock, patch
from django.http import JsonResponse
from django.test import RequestFactory, SimpleTestCase, override_settings
from players.onboarding import Profiles
from utils.account_mfa import AccountMfaMiddleware

@override_settings(ACCOUNT_MFA_MODE="required")
class AccountMfaTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.next = Mock(return_value=JsonResponse({"ok": True}))
        self.middleware = AccountMfaMiddleware(self.next)

    def request(self, path="/players/onboarding/me/", method="get", **headers):
        return getattr(self.factory, method)(path, HTTP_AUTHORIZATION="Bearer signed.test.jwt", **headers)

    @patch("utils.account_mfa.auth.verify_id_token", return_value={"uid": "old"})
    def test_existing_and_new_accounts_cannot_skip_setup(self, verify):
        for uid in ["old", "new"]:
            verify.return_value = {"uid": uid, "firebase": {"sign_in_provider": "google.com"}}
            self.assertEqual(self.middleware(self.request()).status_code, 403)
        self.next.assert_not_called()

    @patch("utils.account_mfa.auth.verify_id_token", return_value={"uid": "user", "firebase": {"sign_in_second_factor": "totp"}})
    def test_verified_totp_session_can_use_player_api(self, verify):
        self.assertEqual(self.middleware(self.request()).status_code, 200)

    @patch("utils.account_mfa.auth.verify_id_token", side_effect=ValueError("expired"))
    def test_invalid_token_is_rejected(self, verify):
        self.assertEqual(self.middleware(self.request()).status_code, 401)

    @patch("utils.account_mfa.auth.verify_id_token")
    def test_only_bootstrap_post_is_available_before_enrollment(self, verify):
        self.assertEqual(self.middleware(self.request("/players/onboarding/session/", "post")).status_code, 200)
        verify.assert_not_called()
        verify.return_value = {"uid": "new"}
        self.assertEqual(self.middleware(self.request("/players/onboarding/session/", "get")).status_code, 403)
        self.assertEqual(self.middleware(self.request("/players/onboarding/submit/", "post")).status_code, 403)

    @patch("utils.account_mfa.auth.verify_id_token")
    def test_public_and_minecraft_key_requests_use_existing_handlers(self, verify):
        self.assertEqual(self.middleware(self.factory.get("/api/health/")).status_code, 200)
        self.assertEqual(self.middleware(self.factory.get("/markets/", HTTP_AUTHORIZATION="Bearer minecraft-key")).status_code, 200)
        self.assertEqual(self.middleware(self.factory.options("/players/")).status_code, 200)
        verify.assert_not_called()

    @override_settings(ACCOUNT_MFA_MODE="off")
    @patch("utils.account_mfa.auth.verify_id_token")
    def test_disabled_rollout_preserves_existing_behavior(self, verify):
        self.assertEqual(self.middleware(self.request()).status_code, 200)
        verify.assert_not_called()

    def test_new_account_receives_mfa_policy_before_character_creation(self):
        service = Profiles.__new__(Profiles)
        service.db = Mock()
        service.db.players.find_one.return_value = None
        service.db.economy_accounts.find_one.return_value = None
        service.get = Mock(return_value={"id": "new", "status": "DRAFT", "name": "", "surname": ""})
        service.settings = Mock(return_value={"required_fields": ["name"]})
        result = service.snapshot("new")
        self.assertEqual(result["account_mfa"], "required")
        self.assertTrue(result["needs_onboarding"])
        self.assertFalse(result["player_ready"])
        self.assertIsNone(result["rank"])
