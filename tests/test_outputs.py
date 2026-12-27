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


PICK = readme.PICKS_CATEGORY
PAGES = "pages"
STAR = "<picture>![RJNY's Essentials][star]</picture>"


class CategoryTablesTest(unittest.TestCase):
    def setUp(self) -> None:
        apps = [
            make_app(name="Zeta", categories=["Utilities"], additionalSettings={"about": "Zeta tool"}),
            make_app(name="beta", categories=["Utilities", "Emulator", PICK]),
            make_app(name="Hidden", categories=["Emulator"], meta={"excludeFromExport": True}),
        ]
        self.tables = readme.generate_category_tables(apps, PAGES)

    def _section(self, category: str) -> str:
        return self.tables.split(f"### {category}\n")[1].split("###")[0]

    def _row(self, category: str, name: str) -> str:
        rows = [line for line in self._section(category).splitlines() if f"[{name}](" in line]
        self.assertEqual(len(rows), 1)
        return rows[0]

    def test_categories_are_sorted(self) -> None:
        self.assertLess(self.tables.index("### Emulator"), self.tables.index("### Utilities"))

    def test_picks_category_has_no_table(self) -> None:
        self.assertNotIn(f"### {PICK}", self.tables)

    def test_an_app_appears_in_each_of_its_categories(self) -> None:
        self.assertIn("[beta](", self._section("Emulator"))
        self.assertIn("[beta](", self._section("Utilities"))

    def test_rows_sort_by_name_ignoring_case(self) -> None:
        section = self._section("Utilities")
        self.assertLess(section.index("[beta]("), section.index("[Zeta]("))

    def test_header_has_blank_get_app_description(self) -> None:
        self.assertIn(
            "| &#8199;&#8199;&#8199; | Get | App | Description |\n|:--:|:---:|-----|-------------|\n", self.tables
        )

    def test_picks_are_starred(self) -> None:
        self.assertTrue(
            self._row("Utilities", "beta").startswith(
                f"| {STAR} | [![Add to Obtainium][get]][beta] | [beta](https://github.com/example/emu) |"
            )
        )
        self.assertTrue(self._row("Utilities", "Zeta").startswith("|  | [![Add to Obtainium][get]][zeta] | [Zeta]("))

    def test_get_cell_is_a_reference_link_around_the_icon(self) -> None:
        self.assertIn("| [![Add to Obtainium][get]][zeta] |", self._row("Utilities", "Zeta"))

    def test_table_only_apps_are_listed_with_an_install_link(self) -> None:
        self.assertIn("][hidden] |", self._row("Emulator", "Hidden"))

    def test_link_definitions_are_listed_once_per_app(self) -> None:
        self.assertEqual(self.tables.count("\n[beta]: https://apps.obtainium.imranr.dev/redirect?r="), 1)
        self.assertEqual(self.tables.count("\n[get]: pages/obtainium.svg"), 1)
        self.assertEqual(self.tables.count("\n[star]: pages/star.svg"), 1)

    def test_intro_shows_the_icon_and_the_star_legend(self) -> None:
        self.assertIn("\n![Add to Obtainium][get] = Add to Obtainium\n", self.tables)
        self.assertIn(
            f"\n{STAR} = RJNY's Essentials: The apps every device should have.\n",
            self.tables,
        )
        self.assertNotIn("⭐", self.tables)

    def test_name_override_is_shown(self) -> None:
        tables = readme.generate_category_tables([make_app(meta={"nameOverride": "Shown Name"})], PAGES)
        self.assertIn("[Shown Name](", tables)

    def test_description_comes_from_about(self) -> None:
        tables = readme.generate_category_tables([make_app(additionalSettings={"about": "Example emulator"})], PAGES)
        self.assertIn("](https://github.com/example/emu) | Example emulator |\n", tables)

    def test_missing_description_shows_a_placeholder(self) -> None:
        for settings in ({}, {"about": ""}, {"about": "  "}):
            with self.subTest(settings=settings):
                tables = readme.generate_category_tables([make_app(additionalSettings=settings)], PAGES)
                self.assertIn("](https://github.com/example/emu) | _No description yet_ |\n", tables)

    def test_description_cannot_break_the_table_row(self) -> None:
        tables = readme.generate_category_tables([make_app(additionalSettings={"about": "One | two\nthree"})], PAGES)
        self.assertIn("| One \\| two three |", tables)


class BuildReadmeTest(unittest.TestCase):
    def _build(self, output: Path) -> str:
        pages = {"header.md": "HEADER\n", "faq.md": "\nFAQ", "footer.md": "FOOTER\n\n"}
        with mock.patch.object(readme, "_read_page", side_effect=pages.__getitem__):
            return readme.build_readme([make_app()], output)

    def test_stitches_pages_around_the_table(self) -> None:
        built = self._build(readme.REPO_ROOT / "README.md")
        self.assertTrue(built.startswith("HEADER\n\n## What's in the Pack"))
        self.assertLess(built.index("### Emulator"), built.index("FAQ"))
        self.assertTrue(built.endswith("FAQ\n\nFOOTER\n"))

    def test_image_paths_are_relative_to_the_output(self) -> None:
        self.assertIn("[get]: pages/obtainium.svg", self._build(readme.REPO_ROOT / "README.md"))
        self.assertIn("[get]: ../pages/obtainium.svg", self._build(readme.REPO_ROOT / "out" / "README.md"))
        self.assertIn("[star]: ../pages/star.svg", self._build(readme.REPO_ROOT / "out" / "README.md"))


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
