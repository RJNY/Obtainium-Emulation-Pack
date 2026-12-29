import importlib
import json
import unittest
from unittest import mock
from urllib.error import HTTPError

import http_client
from tests.fixtures import make_app

live_test = importlib.import_module("test-apps")

PROJECT = {"path_with_namespace": "droiddeck/DroidDeck", "archived": False}
NORMAL_APK = "https://gitlab.com/droiddeck/DroidDeck/-/releases/0.9.1/downloads/DroidDeck-0.9.1.apk"
FILTER = r"DroidDeck-[0-9.]+\.apk$"


def _release(tag: str, *links: tuple[str, str]) -> dict:
    return {
        "tag_name": tag,
        "name": f"DroidDeck {tag}",
        "assets": {
            "links": [
                {"name": name, "direct_asset_url": url, "url": f"https://gitlab.com/api/v4/raw/{name}"}
                for name, url in links
            ]
        },
    }


def _download(name: str, tag: str = "0.9.1") -> str:
    return f"https://gitlab.com/droiddeck/DroidDeck/-/releases/{tag}/downloads/{name}"


RELEASES = [
    _release(
        "0.9.1",
        ("SHA256SUMS.txt", _download("SHA256SUMS.txt")),
        ("DroidDeck-0.9.1-ludashi.apk", _download("DroidDeck-0.9.1-ludashi.apk")),
        ("DroidDeck-0.9.1-antutu.apk", _download("DroidDeck-0.9.1-antutu.apk")),
        ("DroidDeck-0.9.1-pubg.apk", _download("DroidDeck-0.9.1-pubg.apk")),
        ("DroidDeck-0.9.1.apk", NORMAL_APK),
    ),
    _release("0.9.0", ("DroidDeck-0.9.0.apk", _download("DroidDeck-0.9.0.apk", "0.9.0"))),
]


def _response(url: str, project: dict | None = None, releases: list | None = None) -> http_client.Response:
    body = json.dumps(releases if "/releases" in url else (project if project is not None else PROJECT))
    return http_client.Response(body.encode(), {}, url)


class GitLabProjectUrlTest(unittest.TestCase):
    def test_simple_project(self) -> None:
        self.assertEqual(
            live_test._parse_gitlab_project("https://gitlab.com/droiddeck/DroidDeck"),
            ("gitlab.com", "droiddeck/DroidDeck"),
        )

    def test_subgroups_keep_every_segment(self) -> None:
        self.assertEqual(
            live_test._parse_gitlab_project("https://gitlab.com/group/sub/project"),
            ("gitlab.com", "group/sub/project"),
        )

    def test_strips_git_suffix_trailing_slash_and_release_path(self) -> None:
        for url in (
            "https://gitlab.com/droiddeck/DroidDeck.git",
            "https://gitlab.com/droiddeck/DroidDeck/",
            "https://gitlab.com/droiddeck/DroidDeck/-/releases",
        ):
            self.assertEqual(live_test._parse_gitlab_project(url)[1], "droiddeck/DroidDeck", url)

    def test_needs_a_project_path(self) -> None:
        with self.assertRaises(ValueError):
            live_test._parse_gitlab_project("https://gitlab.com/droiddeck")


class GitLabAssetsTest(unittest.TestCase):
    def test_keeps_only_apk_links(self) -> None:
        assets = live_test._gitlab_release_assets(RELEASES[0])
        self.assertEqual(len(assets), 4)
        self.assertTrue(all(a["name"].endswith(".apk") for a in assets))

    def test_uses_direct_asset_url_and_names_an_unnamed_link(self) -> None:
        release = _release("1.0", ("", _download("app-1.0.apk")))
        release["assets"]["links"].append(
            {"name": "app.apk", "url": _download("app.apk"), "direct_asset_url": "https://gitlab.com/direct/app.apk"}
        )
        assets = live_test._gitlab_release_assets(release)
        self.assertEqual(
            assets,
            [
                {"name": "app-1.0.apk", "browser_download_url": _download("app-1.0.apk")},
                {"name": "app.apk", "browser_download_url": "https://gitlab.com/direct/app.apk"},
            ],
        )


class GitLabSourceTest(unittest.TestCase):
    def _test(self, releases: list, settings: dict | None = None, project: dict | None = None):
        app = make_app(
            id="com.droiddeck.launcher",
            url="https://gitlab.com/droiddeck/DroidDeck",
            name="Droiddeck",
            overrideSource="GitLab",
            additionalSettings=settings or {},
        )
        with mock.patch.object(
            live_test, "fetch_json", side_effect=lambda url, **kw: _response(url, project, releases)
        ):
            return live_test.test_app(app)

    def test_finds_the_normal_build_on_the_latest_release(self) -> None:
        result = self._test(RELEASES, settings={"apkFilterRegEx": FILTER})
        self.assertTrue(result.passed, result.error)
        self.assertEqual(result.version, "0.9.1")
        self.assertEqual(result.apk_urls, [NORMAL_APK])
        self.assertEqual(result.warnings, [])

    def test_without_a_filter_returns_every_apk_link(self) -> None:
        result = self._test(RELEASES)
        self.assertEqual(result.apk_count, 4)

    def test_moved_project_warns(self) -> None:
        result = self._test(RELEASES, project={"path_with_namespace": "newgroup/DroidDeck", "archived": False})
        self.assertTrue(any("newgroup/DroidDeck" in w for w in result.repo_warnings))

    def test_archived_project_warns(self) -> None:
        result = self._test(RELEASES, project={"path_with_namespace": "droiddeck/DroidDeck", "archived": True})
        self.assertTrue(any("archived" in w for w in result.repo_warnings))

    def test_falls_back_to_an_older_release_with_apks(self) -> None:
        releases = [_release("0.9.2", ("SHA256SUMS.txt", _download("SHA256SUMS.txt"))), *RELEASES]
        result = self._test(releases)
        self.assertTrue(result.passed, result.error)
        self.assertEqual(result.version, "0.9.1")

    def test_no_matching_release_is_an_error(self) -> None:
        releases = [_release("0.9.2", ("SHA256SUMS.txt", _download("SHA256SUMS.txt")))]
        result = self._test(releases, settings={"fallbackToOlderReleases": False})
        self.assertFalse(result.passed)
        self.assertIn("No releases with matching APK assets", result.error)

    def test_empty_release_list_is_an_error(self) -> None:
        result = self._test([])
        self.assertFalse(result.passed)
        self.assertEqual(result.error, "No releases found")

    def test_api_error_is_reported(self) -> None:
        app = make_app(url="https://gitlab.com/droiddeck/DroidDeck", overrideSource="GitLab")
        error = HTTPError("https://gitlab.com", 404, "Not Found", {}, None)
        with mock.patch.object(live_test, "fetch_json", side_effect=error):
            result = live_test.test_app(app)
        self.assertFalse(result.passed)
        self.assertIn("GitLab API error", result.error)

    def test_bad_url_is_reported(self) -> None:
        app = make_app(url="https://gitlab.com/droiddeck", overrideSource="GitLab")
        result = live_test.test_app(app)
        self.assertFalse(result.passed)
        self.assertIn("Cannot parse GitLab project", result.error)

    def test_private_token_is_sent_when_configured(self) -> None:
        urls = []

        def fake(url, **kwargs):
            urls.append(url)
            return _response(url, PROJECT, RELEASES)

        app = make_app(url="https://gitlab.com/droiddeck/DroidDeck", overrideSource="GitLab")
        with mock.patch.object(live_test, "fetch_json", side_effect=fake):
            live_test.test_gitlab(app, {"gitlab-creds": "glpat-test", "fallbackToOlderReleases": True})
        self.assertTrue(any("private_token=glpat-test" in u for u in urls))


if __name__ == "__main__":
    unittest.main()
