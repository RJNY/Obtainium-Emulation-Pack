import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pack
from tests.fixtures import make_app


class AppSlugTest(unittest.TestCase):
    def test_kebab_cases_the_name(self) -> None:
        self.assertEqual(pack.app_slug(make_app(name="Dolphin Emulator (Dev build)")), "dolphin-emulator-dev-build")

    def test_folds_accents_to_ascii(self) -> None:
        self.assertEqual(pack.app_slug(make_app(name="Daijishō (Legacy)")), "daijisho-legacy")

    def test_strips_leading_and_trailing_punctuation(self) -> None:
        self.assertEqual(pack.app_slug(make_app(name="Play!")), "play")
        self.assertEqual(pack.app_slug(make_app(name="SLOT.")), "slot")

    def test_prefers_name_override(self) -> None:
        app = make_app(name="winlator", meta={"nameOverride": "Winlator CMod"})
        self.assertEqual(pack.app_slug(app), "winlator-cmod")

    def test_non_latin_name_gives_empty_slug(self) -> None:
        self.assertEqual(pack.app_slug(make_app(name="東方")), "")


class NormalizeAppTest(unittest.TestCase):
    def test_drops_default_top_level_fields(self) -> None:
        app = make_app(preferredApkIndex=0, allowIdChange=False)
        self.assertNotIn("preferredApkIndex", pack.normalize_app(app))
        self.assertNotIn("allowIdChange", pack.normalize_app(app))

    def test_keeps_non_default_top_level_fields(self) -> None:
        normalized = pack.normalize_app(make_app(preferredApkIndex=1, allowIdChange=True))
        self.assertEqual(normalized["preferredApkIndex"], 1)
        self.assertTrue(normalized["allowIdChange"])

    def test_orders_app_and_settings_keys(self) -> None:
        app = make_app(additionalSettings={"about": "x", "includePrereleases": True})
        shuffled = dict(reversed(list(app.items())))
        normalized = pack.normalize_app(shuffled)
        self.assertEqual(list(normalized)[:4], ["id", "url", "author", "name"])
        self.assertEqual(list(normalized["additionalSettings"]), ["includePrereleases", "about"])


class LoadAppFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.apps_dir = self.tmp / "apps"
        self.apps_dir.mkdir()

    def _patch_legacy_file(self, path: Path) -> mock._patch:
        return mock.patch.object(pack, "LEGACY_APPS_FILE", path)

    def test_loads_files_sorted_by_name(self) -> None:
        for name in ("b", "a"):
            (self.apps_dir / f"{name}.json").write_text(json.dumps(make_app(name=name)))
        with self._patch_legacy_file(self.tmp / "missing.json"):
            names = [app["name"] for app in pack.load_apps(self.apps_dir)]
        self.assertEqual(names, ["a", "b"])

    def test_rejects_legacy_applications_json(self) -> None:
        legacy = self.tmp / "applications.json"
        legacy.write_text("{}")
        with self._patch_legacy_file(legacy), self.assertRaisesRegex(pack.PackError, "was replaced"):
            pack.load_apps(self.apps_dir)

    def test_rejects_invalid_json(self) -> None:
        (self.apps_dir / "bad.json").write_text("{")
        with self._patch_legacy_file(self.tmp / "missing.json"), self.assertRaisesRegex(pack.PackError, "invalid JSON"):
            pack.load_apps(self.apps_dir)

    def test_rejects_non_object(self) -> None:
        (self.apps_dir / "list.json").write_text("[]")
        with self._patch_legacy_file(self.tmp / "missing.json"), self.assertRaisesRegex(pack.PackError, "one app object"):
            pack.load_apps(self.apps_dir)


if __name__ == "__main__":
    unittest.main()
