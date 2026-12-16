from django.test import SimpleTestCase, override_settings

from .admin_mfa import admin_mfa_satisfied


class AdminSessionMfaTests(SimpleTestCase):
    @override_settings(ADMIN_MFA_MODE="off")
    def test_existing_admin_session_is_allowed_before_rollout(self):
        self.assertTrue(admin_mfa_satisfied({"uid": "admin"}))

    @override_settings(ADMIN_MFA_MODE="optional")
    def test_optional_enrollment_does_not_block_admins(self):
        self.assertTrue(admin_mfa_satisfied({"firebase": {"sign_in_provider": "google.com"}}))

    @override_settings(ADMIN_MFA_MODE="required")
    def test_only_a_session_signed_in_with_totp_is_allowed(self):
        for token in ({}, {"firebase": None}, {"firebase": "totp"}, {"sign_in_second_factor": "totp"},
                      {"firebase": {"sign_in_provider": "google.com"}},
                      {"firebase": {"sign_in_second_factor": "phone"}}):
            with self.subTest(token=token):
                self.assertFalse(admin_mfa_satisfied(token))
        self.assertTrue(admin_mfa_satisfied({"firebase": {
            "sign_in_provider": "google.com", "sign_in_second_factor": "totp",
        }}))
