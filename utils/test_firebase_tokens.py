from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from .firebase_tokens import verify_firebase_token

class RequestTokenTests(TestCase):
    @patch("utils.firebase_tokens.auth.verify_id_token", return_value={"uid": "me"})
    def test_same_token_in_one_request_is_verified_once(self, verify):
        request = SimpleNamespace()
        self.assertEqual(verify_firebase_token("one", request), {"uid": "me"})
        self.assertEqual(verify_firebase_token("one", request), {"uid": "me"})
        verify.assert_called_once_with("one")

    @patch("utils.firebase_tokens.auth.verify_id_token", side_effect=[{"uid": "one"}, {"uid": "two"}])
    def test_different_token_is_not_reused(self, verify):
        request = SimpleNamespace()
        self.assertEqual(verify_firebase_token("one", request)["uid"], "one")
        self.assertEqual(verify_firebase_token("two", request)["uid"], "two")
        self.assertEqual(verify.call_count, 2)

    @patch("utils.firebase_tokens.auth.verify_id_token", return_value={"uid": "me"})
    def test_no_cache_between_requests_or_socket_calls(self, verify):
        verify_firebase_token("one", SimpleNamespace())
        verify_firebase_token("one", SimpleNamespace())
        verify_firebase_token("one")
        verify_firebase_token("one")
        self.assertEqual(verify.call_count, 4)

    @patch("utils.firebase_tokens.auth.verify_id_token", side_effect=ValueError("invalid"))
    def test_failure_is_never_cached(self, verify):
        request = SimpleNamespace()
        for _ in range(2):
            with self.assertRaises(ValueError):
                verify_firebase_token("invalid", request)
        self.assertFalse(hasattr(request, "_verified_firebase_token"))
        self.assertEqual(verify.call_count, 2)

    def test_middleware_and_admin_handler_share_one_verification(self):
        from django.test import RequestFactory, override_settings
        from django.http import JsonResponse
        from utils.account_mfa import AccountMfaMiddleware
        from utils.decorators import admin_required
        token = {"uid": "me", "firebase": {"sign_in_second_factor": "totp"}}
        request = RequestFactory().get("/admin/probe", HTTP_AUTHORIZATION="Bearer signed.test.jwt")
        with override_settings(ACCOUNT_MFA_MODE="required", ADMIN_MFA_MODE="required"), \
                patch("utils.firebase_tokens.auth.verify_id_token", return_value=token) as verify, \
                patch("players.models.Player.objects.get", return_value=SimpleNamespace(rank="Admin")):
            response = AccountMfaMiddleware(admin_required(lambda request: JsonResponse({"ok": True})))(request)
        self.assertEqual(response.status_code, 200)
        verify.assert_called_once_with("signed.test.jwt")
