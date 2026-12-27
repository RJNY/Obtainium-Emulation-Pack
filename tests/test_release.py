import importlib
import unittest

from tests.fixtures import make_app

release = importlib.import_module("release")


def _keyed(*apps: dict) -> dict[str, dict]:
    return {release.app_slug(app): app for app in apps}


def _names(apps: list[dict]) -> list[str]:
    return [app["name"] for app in apps]


class DiffAppsTest(unittest.TestCase):
    def test_added_changed_removed(self) -> None:
        kept = make_app(name="Kept")
        old = _keyed(
            kept,
            make_app(name="Changed", url="https://github.com/a/b"),
            make_app(name="Gone", id="gone", url="https://x/gone"),
        )
        new = _keyed(
            kept,
            make_app(name="Changed", url="https://github.com/a/c"),
            make_app(name="New", id="new", url="https://x/new"),
        )
        added, changed, removed = release.diff_apps(old, new)
        self.assertEqual((_names(added), _names(changed), _names(removed)), (["New"], ["Changed"], ["Gone"]))

    def test_formatting_only_changes_are_ignored(self) -> None:
        old = _keyed(make_app(preferredApkIndex=0, additionalSettings='{"about": "x"}'))
        new = _keyed(make_app(additionalSettings={"about": "x"}))
        self.assertEqual(release.diff_apps(old, new), ([], [], []))

    def test_meta_only_changes_are_ignored(self) -> None:
        old = _keyed(make_app(meta={"urlOverride": "https://a"}))
        new = _keyed(make_app(meta={"urlOverride": "https://b"}))
        self.assertEqual(release.diff_apps(old, new), ([], [], []))

    def test_rename_without_config_change_is_not_reported(self) -> None:
        old = _keyed(make_app())
        new = _keyed(make_app(meta={"nameOverride": "Renamed Emu"}))
        self.assertEqual(release.diff_apps(old, new), ([], [], []))

    def test_rename_with_config_change_is_one_update(self) -> None:
        old = _keyed(make_app())
        new = _keyed(make_app(name="Renamed Emu", additionalSettings={"about": "new"}))
        added, changed, removed = release.diff_apps(old, new)
        self.assertEqual((added, _names(changed), removed), ([], ["Renamed Emu"], []))


class SummaryNoiseTest(unittest.TestCase):
    def test_readme_bot_commits_are_skipped_whatever_the_message(self) -> None:
        self.assertTrue(release.is_summary_noise("github-actions[bot]", "auto(bot): regenerate README"))
        self.assertTrue(release.is_summary_noise("github-actions[bot]", "chore: regenerate README"))

    def test_merges_and_release_commits_are_skipped(self) -> None:
        self.assertTrue(release.is_summary_noise("Richard Macias", "Merge pull request #1 from a/b"))
        self.assertTrue(release.is_summary_noise("Richard Macias", "release: v9.0.0"))

    def test_human_commits_are_kept(self) -> None:
        self.assertFalse(release.is_summary_noise("Richard Macias", "add Azahar RF"))


class VersionTest(unittest.TestCase):
    def test_suggests_next_versions(self) -> None:
        self.assertEqual(release.suggest_versions("v8.2.0"), {"patch": "v8.2.1", "minor": "v8.3.0", "major": "v9.0.0"})

    def test_rejects_non_semver(self) -> None:
        with self.assertRaises(ValueError):
            release.parse_semver("v8.2")


class GithubUsernameTest(unittest.TestCase):
    def test_extracts_username_from_noreply_email(self) -> None:
        self.assertEqual(release.extract_github_username("123+RJNY@users.noreply.github.com"), "RJNY")

    def test_ignores_other_emails(self) -> None:
        self.assertIsNone(release.extract_github_username("someone@example.com"))


if __name__ == "__main__":
    unittest.main()


class AppTableRowTest(unittest.TestCase):
    def test_added_row_has_install_link_and_change(self) -> None:
        row = release.make_app_table_row(make_app(name="New"), "Added")
        self.assertTrue(row.endswith(f"| [Add to Obtainium!][{release.app_slug(make_app(name='New'))}] | Added |"))

    def test_removed_row_has_no_install_link(self) -> None:
        self.assertTrue(release.make_app_table_row(make_app(), "Removed").endswith("| - | Removed |"))

    def test_header_matches_row_columns(self) -> None:
        self.assertTrue(release.CHANGES_TABLE_HEADER.startswith("| App | Add to Obtainium | Change |\n"))
