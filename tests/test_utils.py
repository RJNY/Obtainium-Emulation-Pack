import json
import unittest
import urllib.parse

import utils
from constants import OBTAINIUM_LINK_FIELDS, OBTAINIUM_SCHEME, REDIRECT_URL
from tests.fixtures import make_app


class DetectSourceTest(unittest.TestCase):
    def test_matches_host_and_subdomains(self) -> None:
        self.assertEqual(utils.detect_source_from_url("https://github.com/a/b"), "GitHub")
        self.assertEqual(utils.detect_source_from_url("https://www.github.com/a/b"), "GitHub")
        self.assertEqual(utils.detect_source_from_url("https://en.uptodown.com/android"), "Uptodown")

    def test_only_strips_a_www_prefix(self) -> None:
        self.assertIsNone(utils.detect_source_from_url("https://wgithub.com/a/b"))

    def test_unknown_host(self) -> None:
        self.assertIsNone(utils.detect_source_from_url("https://example.com/app.apk"))


class EffectiveSourceTest(unittest.TestCase):
    def test_override_wins(self) -> None:
        self.assertEqual(utils.effective_source(make_app(overrideSource="HTML")), "HTML")

    def test_falls_back_to_url_host(self) -> None:
        app = make_app(url="https://codeberg.org/a/b")
        del app["overrideSource"]
        self.assertEqual(utils.effective_source(app), "Codeberg")


class ParseOwnerRepoTest(unittest.TestCase):
    def test_parses_owner_repo_and_lowercased_host(self) -> None:
        self.assertEqual(
            utils.parse_owner_repo("https://GitHub.com/Owner/Repo/releases"), ("Owner", "Repo", "github.com")
        )

    def test_rejects_url_without_repo(self) -> None:
        with self.assertRaises(ValueError):
            utils.parse_owner_repo("https://github.com/owner")


class AppFieldDefaultsTest(unittest.TestCase):
    def test_hydrate_restores_defaults_without_overwriting(self) -> None:
        hydrated = utils.hydrate_app_fields(make_app(preferredApkIndex=2))
        self.assertEqual(hydrated["preferredApkIndex"], 2)
        self.assertIs(hydrated["allowIdChange"], False)

    def test_strip_only_removes_values_equal_in_type_and_value(self) -> None:
        stripped = utils.strip_app_field_defaults(make_app(preferredApkIndex=False, allowIdChange=False))
        self.assertIn("preferredApkIndex", stripped)
        self.assertNotIn("allowIdChange", stripped)


class SettingsHydrationTest(unittest.TestCase):
    def test_only_includes_keys_for_the_source(self) -> None:
        github = utils.get_defaults_for_source("GitHub")
        self.assertIn("includePrereleases", github)
        self.assertNotIn("intermediateLink", github)

    def test_sparse_values_override_defaults(self) -> None:
        hydrated = utils.hydrate_settings({"includePrereleases": True}, "GitHub")
        self.assertTrue(hydrated["includePrereleases"])
        self.assertTrue(hydrated["fallbackToOlderReleases"])

    def test_defaults_are_copies(self) -> None:
        utils.get_defaults_for_source("HTML")["requestHeader"].append("mutated")
        self.assertEqual(len(utils.get_defaults_for_source("HTML")["requestHeader"]), 1)

    def test_accepts_stringified_settings(self) -> None:
        app = make_app(additionalSettings=json.dumps({"about": "x"}))
        self.assertEqual(utils.get_additional_settings(app), {"about": "x"})


class ExportAppTest(unittest.TestCase):
    def setUp(self) -> None:
        app = make_app(additionalSettings={"about": "x"}, meta={"nameOverride": "Other"})
        self.exported = utils.export_app(app)

    def test_drops_meta(self) -> None:
        self.assertNotIn("meta", self.exported)

    def test_restores_top_level_defaults(self) -> None:
        self.assertEqual(self.exported["preferredApkIndex"], 0)
        self.assertIs(self.exported["allowIdChange"], False)

    def test_stringifies_hydrated_settings(self) -> None:
        settings = json.loads(self.exported["additionalSettings"])
        self.assertEqual(settings["about"], "x")
        self.assertEqual(settings["sortMethodChoice"], "date")


class ObtainiumLinkTest(unittest.TestCase):
    def test_payload_has_link_fields_in_order(self) -> None:
        link = utils.make_obtainium_link(make_app())
        prefix = f"{REDIRECT_URL}?r={OBTAINIUM_SCHEME}"
        self.assertTrue(link.startswith(prefix))
        payload = json.loads(urllib.parse.unquote(link.removeprefix(prefix)))
        self.assertEqual(list(payload), OBTAINIUM_LINK_FIELDS)
        self.assertEqual(payload["preferredApkIndex"], 0)


class OrderKeysTest(unittest.TestCase):
    def test_known_keys_first_then_original_order(self) -> None:
        ordered = utils.order_keys({"z": 1, "b": 2, "a": 3}, ["a", "b"])
        self.assertEqual(list(ordered), ["a", "b", "z"])


if __name__ == "__main__":
    unittest.main()
