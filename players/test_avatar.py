from copy import deepcopy
from types import SimpleNamespace
from django.test import SimpleTestCase
from players.avatar import DEFAULT_AVATAR, OPTIONS, resolve_avatar, validate_avatar, attach_avatars
from players.onboarding import Profiles, ProfileError, DEFAULT_SETTINGS

class AvatarTests(SimpleTestCase):
    def test_all_options_are_valid_and_canonical(self):
        for key in DEFAULT_AVATAR:
            if key == "version": continue
            for option in OPTIONS[key]:
                value={**DEFAULT_AVATAR,key:option["id"]}
                self.assertEqual(validate_avatar(value),value)
    def test_untrusted_and_unknown_options_are_rejected(self):
        for value in (None,[],"<svg>",{**DEFAULT_AVATAR,"version":True},{**DEFAULT_AVATAR,"money":99},{**DEFAULT_AVATAR,"hair":"https://example.com"},{**DEFAULT_AVATAR,"skin":[]},{}):
            with self.assertRaises(ValueError):validate_avatar(value)
    def test_old_appearances_are_stable_and_not_mutated(self):
        old={"version":1,"hair":"unknown"};before=deepcopy(old)
        self.assertEqual(resolve_avatar(old,"scholar")["outfit"],"scholar");self.assertEqual(old,before)
        self.assertNotEqual(resolve_avatar(None,"scholar"),resolve_avatar(None,"ranger"))
    def test_onboarding_accepts_structured_appearance_but_not_protected_fields(self):
        service=object.__new__(Profiles)
        self.assertEqual(service.validate_fields({"avatar":DEFAULT_AVATAR},DEFAULT_SETTINGS),{"avatar":DEFAULT_AVATAR})
        for value in ({"avatar":{"version":1}},{"avatar":DEFAULT_AVATAR,"rank":"Admin"}):
            with self.assertRaises(ProfileError):service.validate_fields(value,DEFAULT_SETTINGS)
    def test_public_list_uses_one_projected_lookup_and_hides_internal_ids(self):
        calls=[]
        class Collection:
            def find(self,query,projection):
                calls.append((query,projection));return [{"id":"a","portrait":"scholar","history":["private"]}]
        bank=SimpleNamespace(db=SimpleNamespace(player_registration_profiles=Collection()))
        source=[{"id":"a","name":"A"},{"id":"b","name":"B"}]
        result=attach_avatars(source,hide_ids=True,bank=bank)
        self.assertEqual(len(calls),1);self.assertEqual(calls[0][0]["status"],"ACTIVE")
        self.assertNotIn("history",result[0]);self.assertNotIn("id",result[0]);self.assertEqual(source[0]["id"],"a")
        self.assertEqual(result[0]["avatar"]["outfit"],"scholar");self.assertEqual(result[1]["avatar"],DEFAULT_AVATAR)

    def test_existing_v1_payloads_get_neutral_defaults_without_losing_choices(self):
        from players.avatar import REQUIRED
        old={key:DEFAULT_AVATAR[key] for key in REQUIRED};old["hair"]="braid"
        normalized=validate_avatar(old)
        self.assertEqual(normalized["hair"],"braid");self.assertEqual(normalized["headwear"],"none");self.assertEqual(normalized["scene"],"plain")
        self.assertEqual(set(normalized),set(DEFAULT_AVATAR));self.assertNotIn("headwear",old)
