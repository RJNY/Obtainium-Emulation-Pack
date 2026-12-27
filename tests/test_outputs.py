import importlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.fixtures import make_app

readme = importlib.import_module("generate-readme")
minify = importlib.import_module("minify-json")

SETTINGS = {"categories": "{}"}


class CategoryTablesTest(unittest.TestCase):
    def setUp(self) -> None:
        apps = [
            make_app(name="Zeta", categories=["Utilities"]),
            make_app(name="beta", categories=["Utilities", "Emulator"]),
            make_app(name="Hidden", categories=["Emulator"], meta={"excludeFromExport": True}),
        ]
        self.tables = readme.generate_category_tables(apps)

    def _section(self, category: str) -> str:
        return self.tables.split(f"### {category}\n")[1].split("###")[0]

    def test_categories_are_sorted(self) -> None:
        self.assertLess(self.tables.index("### Emulator"), self.tables.index("### Utilities"))

    def test_an_app_appears_in_each_of_its_categories(self) -> None:
        self.assertIn(">beta<", self._section("Emulator"))
        self.assertIn(">beta<", self._section("Utilities"))

    def test_rows_sort_by_name_ignoring_case(self) -> None:
        section = self._section("Utilities")
        self.assertLess(section.index(">beta<"), section.index(">Zeta<"))

    def test_table_only_apps_are_listed_with_an_install_link(self) -> None:
        rows = [line for line in self._section("Emulator").splitlines() if ">Hidden<" in line]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].endswith("Add to Obtainium!</a> |"))

    def test_rows_have_name_and_install_columns_only(self) -> None:
        self.assertIn("| App | Description | Add to Obtainium |\n|-----|-------------|------------------|\n", self.tables)

    def test_tilde_category_sorts_last(self) -> None:
        tables = readme.generate_category_tables([make_app(categories=["~Picks", "Utilities"])])
        self.assertLess(tables.index("### Utilities"), tables.index("### ~Picks"))

    def test_name_override_is_shown(self) -> None:
        tables = readme.generate_category_tables([make_app(meta={"nameOverride": "Shown Name"})])
        self.assertIn(">Shown Name<", tables)

    def test_description_comes_from_about(self) -> None:
        tables = readme.generate_category_tables([make_app(additionalSettings={"about": "Example emulator"})])
        self.assertIn("</a> | Example emulator | <a ", tables)

    def test_missing_description_shows_a_placeholder(self) -> None:
        for settings in ({}, {"about": ""}, {"about": "  "}):
            with self.subTest(settings=settings):
                tables = readme.generate_category_tables([make_app(additionalSettings=settings)])
                self.assertIn("</a> | _No description yet_ | <a ", tables)

    def test_description_cannot_break_the_table_row(self) -> None:
        tables = readme.generate_category_tables([make_app(additionalSettings={"about": "One | two\nthree"})])
        self.assertIn("| One \\| two three |", tables)


class BuildReadmeTest(unittest.TestCase):
    def test_stitches_pages_around_the_table(self) -> None:
        pages = {"header.md": "HEADER\n", "faq.md": "\nFAQ", "footer.md": "FOOTER\n\n"}
        with mock.patch.object(readme, "_read_page", side_effect=pages.__getitem__):
            built = readme.build_readme([make_app()])
        self.assertTrue(built.startswith("HEADER\n\n## What's in the Pack"))
        self.assertLess(built.index("### Emulator"), built.index("FAQ"))
        self.assertTrue(built.endswith("FAQ\n\nFOOTER\n"))


class MinifyJsonTest(unittest.TestCase):
    def _build(self, apps: list[dict]) -> tuple[int, Path]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        output = Path(tmp.name) / "pack.json"
        with (
            mock.patch.object(minify, "load_apps", return_value=apps),
            mock.patch.object(minify, "load_pack_settings", return_value=SETTINGS),
            mock.patch("builtins.print"),
        ):
            return minify.minify_json(output), output

    def test_exports_only_pack_apps_with_settings(self) -> None:
        apps = [make_app(name="Kept"), make_app(name="Hidden", meta={"excludeFromExport": True})]
        status, output = self._build(apps)
        pack = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(status, 0)
        self.assertEqual([app["name"] for app in pack["apps"]], ["Kept"])
        self.assertEqual(pack["settings"], SETTINGS)

    def test_apps_are_in_obtainium_import_form(self) -> None:
        _, output = self._build([make_app(meta={"nameOverride": "X"})])
        [app] = json.loads(output.read_text(encoding="utf-8"))["apps"]
        self.assertNotIn("meta", app)
        self.assertEqual(app["preferredApkIndex"], 0)
        self.assertIsInstance(app["additionalSettings"], str)

    def test_output_is_minified(self) -> None:
        _, output = self._build([make_app()])
        self.assertNotIn("\n", output.read_text(encoding="utf-8"))

    def test_fails_when_nothing_is_exported(self) -> None:
        status, output = self._build([make_app(meta={"excludeFromExport": True})])
        self.assertEqual(status, 1)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
