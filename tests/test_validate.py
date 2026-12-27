import importlib
import json
import unittest
from pathlib import Path

from tests.fixtures import make_app

validate = importlib.import_module("validate-json")


def _errors(app: dict) -> list[str]:
    errors, _ = validate.validate_app(app, "app.json")
    return errors


class ValidateAppTest(unittest.TestCase):
    def test_valid_app_has_no_errors(self) -> None:
        self.assertEqual(_errors(make_app()), [])

    def test_missing_required_field(self) -> None:
        app = make_app()
        del app["author"]
        self.assertTrue(any("missing required field 'author'" in e for e in _errors(app)))

    def test_unknown_top_level_field(self) -> None:
        self.assertTrue(any("unknown field 'installedVersion'" in e for e in _errors(make_app(installedVersion="1"))))

    def test_unknown_category(self) -> None:
        self.assertTrue(any("unknown category 'Emulators'" in e for e in _errors(make_app(categories=["Emulators"]))))

    def test_empty_categories(self) -> None:
        self.assertTrue(any("non-empty list" in e for e in _errors(make_app(categories=[]))))

    def test_invalid_regex(self) -> None:
        app = make_app(additionalSettings={"apkFilterRegEx": "("})
        self.assertTrue(any("invalid regex in 'apkFilterRegEx'" in e for e in _errors(app)))

    def test_browser_user_agent_is_rejected(self) -> None:
        header = [{"requestHeader": "User-Agent: Mozilla/5.0"}]
        app = make_app(overrideSource="HTML", additionalSettings={"requestHeader": header})
        self.assertTrue(any("spoofs a browser" in e for e in _errors(app)))

    def test_unknown_meta_key(self) -> None:
        self.assertTrue(any("unknown meta key" in e for e in _errors(make_app(meta={"excludeFromTable": True}))))

    def test_negative_apk_index(self) -> None:
        self.assertTrue(any("preferredApkIndex" in e for e in _errors(make_app(preferredApkIndex=-1))))


class CheckFileNamesTest(unittest.TestCase):
    def test_correct_name_passes(self) -> None:
        self.assertEqual(validate.check_file_names([(Path("example-emu.json"), make_app())]), [])

    def test_misnamed_file(self) -> None:
        errors = validate.check_file_names([(Path("wrong.json"), make_app())])
        self.assertTrue(any("should be named example-emu.json" in e for e in errors))

    def test_colliding_display_names(self) -> None:
        app_files = [(Path("example-emu.json"), make_app()), (Path("other.json"), make_app(name="Example  Emu"))]
        self.assertTrue(any("collide" in e for e in validate.check_file_names(app_files)))

    def test_empty_slug(self) -> None:
        errors = validate.check_file_names([(Path(".json"), make_app(name="東方"))])
        self.assertTrue(any("nameOverride" in e for e in errors))


class CheckCategoryColorsTest(unittest.TestCase):
    def _settings(self, colors: dict[str, int]) -> dict:
        return {"categories": json.dumps(colors)}

    def test_every_category_has_a_color(self) -> None:
        colors = {name: 1 for name in validate.CATEGORIES}
        self.assertEqual(validate.check_category_colors(self._settings(colors)), [])

    def test_missing_and_unknown_colors(self) -> None:
        colors = {name: 1 for name in validate.CATEGORIES[1:]} | {"Foo": 1}
        errors = validate.check_category_colors(self._settings(colors))
        self.assertEqual(len(errors), 2)

    def test_unparseable_colors(self) -> None:
        self.assertEqual(len(validate.check_category_colors({"categories": "{"})), 1)


class CheckDuplicateIdsTest(unittest.TestCase):
    def test_duplicate_exported_ids(self) -> None:
        self.assertEqual(len(validate.check_duplicate_ids([make_app(), make_app(name="Other")])), 1)

    def test_table_only_app_may_share_an_id(self) -> None:
        table_only = make_app(name="Other", meta={"excludeFromExport": True})
        self.assertEqual(validate.check_duplicate_ids([make_app(), table_only]), [])


if __name__ == "__main__":
    unittest.main()
