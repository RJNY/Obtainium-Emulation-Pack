import importlib
import json
import unittest
from unittest import mock
from urllib.error import URLError

from http_client import Response

add_app = importlib.import_module("add-app")

GITHUB_URL = "https://github.com/example/emu"


def _repo_info(description: str | None) -> Response:
    return Response(json.dumps({"description": description}).encode(), {}, "")


class DescriptionTest(unittest.TestCase):
    def _ask(self, typed: str, **fetch: object) -> str:
        with (
            mock.patch.object(add_app, "fetch_json", **fetch),
            mock.patch("builtins.input", return_value=typed),
            mock.patch("builtins.print"),
        ):
            return add_app._prompt_description(GITHUB_URL, "GitHub")

    def test_enter_accepts_the_repo_description(self) -> None:
        self.assertEqual(self._ask("", return_value=_repo_info("An  emulator")), "An emulator")

    def test_typed_text_wins_over_the_repo_description(self) -> None:
        self.assertEqual(self._ask("Mine", return_value=_repo_info("An emulator")), "Mine")

    def test_can_be_blank_when_the_repo_has_none(self) -> None:
        self.assertEqual(self._ask("", return_value=_repo_info(None)), "")

    def test_a_failed_lookup_still_asks(self) -> None:
        self.assertEqual(self._ask("Mine", side_effect=URLError("offline")), "Mine")

    def test_sources_without_a_known_api_are_not_looked_up(self) -> None:
        with mock.patch.object(add_app, "fetch_json") as fetch_json:
            self.assertEqual(add_app._repo_description("https://example.com/a/b", "HTML"), "")
        fetch_json.assert_not_called()


class GenerateAppEntryTest(unittest.TestCase):
    def _settings(self, **overrides: str) -> dict:
        entry = add_app.generate_app_entry(
            "com.example.emu", GITHUB_URL, "example", "Emu", ["Emulator"], "GitHub", **overrides
        )
        return entry["additionalSettings"]

    def test_description_is_saved_as_about(self) -> None:
        self.assertEqual(self._settings(description="An emulator"), {"about": "An emulator"})

    def test_blank_description_is_left_out(self) -> None:
        self.assertEqual(self._settings(), {})


if __name__ == "__main__":
    unittest.main()


class CategoryMenuTest(unittest.TestCase):
    def _menu_options(self) -> list[str]:
        with (
            mock.patch.object(add_app, "select_menu", return_value="Emulator") as menu,
            mock.patch("builtins.print"),
        ):
            add_app._prompt_category()
        return menu.call_args.args[1]

    def test_menu_hides_the_maintainer_curated_category(self) -> None:
        self.assertNotIn(add_app.PICKS_CATEGORY, self._menu_options())

    def test_menu_offers_every_other_category(self) -> None:
        expected = [category for category in add_app.CATEGORIES if category != add_app.PICKS_CATEGORY]
        self.assertEqual(self._menu_options(), expected)
