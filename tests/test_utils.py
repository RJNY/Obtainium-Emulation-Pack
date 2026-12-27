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


def _link_payload(app: dict) -> dict:
    link = utils.make_obtainium_link(app)
    prefix = f"{REDIRECT_URL}?r={OBTAINIUM_SCHEME}"
    return json.loads(urllib.parse.unquote(link.removeprefix(prefix)))


def _link_settings(app: dict) -> dict:
    return json.loads(_link_payload(app)["additionalSettings"])


class ObtainiumLinkTest(unittest.TestCase):
    def test_link_has_redirect_prefix(self) -> None:
        self.assertTrue(utils.make_obtainium_link(make_app()).startswith(f"{REDIRECT_URL}?r={OBTAINIUM_SCHEME}"))

    def test_payload_keeps_link_field_order_and_drops_null_fields(self) -> None:
        payload = _link_payload(make_app())
        self.assertNotIn("otherAssetUrls", payload)
        self.assertNotIn("apkUrls", payload)
        self.assertEqual(list(payload), [key for key in OBTAINIUM_LINK_FIELDS if key in payload])
        self.assertEqual(payload["preferredApkIndex"], 0)

    def test_omits_false_and_empty_settings_that_obtainium_fills_identically(self) -> None:
        settings = _link_settings(make_app())
        for key in ("includePrereleases", "verifyLatestTag", "filterReleaseTitlesByRegEx", "trackOnly", "appName"):
            self.assertNotIn(key, settings)

    def test_keeps_settings_whose_missing_value_differs_from_the_default(self) -> None:
        settings = _link_settings(make_app())
        self.assertEqual(settings["sortMethodChoice"], "date")
        self.assertIs(settings["fallbackToOlderReleases"], True)
        self.assertIs(settings["autoApkFilterByArch"], True)
        self.assertIs(settings["versionDetection"], True)
        self.assertEqual(settings["apkFilterRegEx"], "")
        self.assertEqual(settings["versionExtractionRegEx"], "")
        self.assertEqual(settings["github-creds"], "")

    def test_keeps_omittable_settings_with_non_default_values(self) -> None:
        settings = _link_settings(make_app(additionalSettings={"includePrereleases": True, "about": "x"}))
        self.assertIs(settings["includePrereleases"], True)
        self.assertEqual(settings["about"], "x")

    def test_keeps_html_request_header_and_intermediate_link_entries_whole(self) -> None:
        hop = {"customLinkFilterRegex": "apk", "filterByLinkText": False, "skipSort": False}
        app = make_app(
            url="https://example.com/downloads",
            overrideSource="HTML",
            additionalSettings={"intermediateLink": [hop]},
        )
        settings = _link_settings(app)
        self.assertIn("requestHeader", settings)
        self.assertIn("defaultPseudoVersioningMethod", settings)
        self.assertEqual(settings["intermediateLink"][0], hop)
        self.assertNotIn("skipSort", settings)

    def test_omits_empty_intermediate_link_list(self) -> None:
        settings = _link_settings(make_app(url="https://example.com/downloads", overrideSource="HTML"))
        self.assertNotIn("intermediateLink", settings)


class OrderKeysTest(unittest.TestCase):
    def test_known_keys_first_then_original_order(self) -> None:
        ordered = utils.order_keys({"z": 1, "b": 2, "a": 3}, ["a", "b"])
        self.assertEqual(list(ordered), ["a", "b", "z"])


if __name__ == "__main__":
    unittest.main()
