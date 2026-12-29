import importlib
import unittest
from unittest import mock
from urllib.error import HTTPError

from tests.fixtures import make_app

live_test = importlib.import_module("test-apps")


class AlphanumericSortTest(unittest.TestCase):
    def test_numeric_runs_compare_as_numbers(self) -> None:
        links = ["app-1.10.apk", "app-1.9.apk", "app-1.2.apk"]
        self.assertEqual(live_test._sort_links(links), ["app-1.2.apk", "app-1.9.apk", "app-1.10.apk"])

    def test_reverse_and_skip(self) -> None:
        links = ["b.apk", "a.apk"]
        self.assertEqual(live_test._sort_links(links, skip_sort=True), links)
        self.assertEqual(live_test._sort_links(links, reverse_sort=True), ["b.apk", "a.apk"])

    def test_sort_by_last_segment(self) -> None:
        links = ["https://x/z/app-2.apk", "https://x/a/app-10.apk"]
        self.assertEqual(
            live_test._sort_links(links, sort_by_last_segment=True), ["https://x/z/app-2.apk", "https://x/a/app-10.apk"]
        )


class ApkFilterTest(unittest.TestCase):
    def test_keeps_matching(self) -> None:
        urls = ["app-arm64.apk", "app-x86.apk"]
        self.assertEqual(live_test._apply_apk_filter(urls, {"apkFilterRegEx": "arm64"}), ["app-arm64.apk"])

    def test_inverted_filter(self) -> None:
        urls = ["app-arm64.apk", "app-x86.apk"]
        settings = {"apkFilterRegEx": "arm64", "invertAPKFilter": True}
        self.assertEqual(live_test._apply_apk_filter(urls, settings), ["app-x86.apk"])


class VersionExtractionTest(unittest.TestCase):
    def test_whole_match_without_group(self) -> None:
        self.assertEqual(
            live_test._extract_version("Emu-v1.2.3.apk", {"versionExtractionRegEx": r"\d+\.\d+\.\d+"}), ("1.2.3", None)
        )

    def test_bare_group_number(self) -> None:
        settings = {"versionExtractionRegEx": r"Emu-(\d+)\.apk", "matchGroupToUse": "1"}
        self.assertEqual(live_test._extract_version("Emu-42.apk", settings), ("42", None))

    def test_concatenated_groups(self) -> None:
        settings = {"versionExtractionRegEx": r"(\d+)-(\d+)", "matchGroupToUse": "$2.$1"}
        self.assertEqual(live_test._extract_version("10-20", settings), ("20.10", None))

    def test_no_match_keeps_raw_version_and_warns(self) -> None:
        version, warning = live_test._extract_version("abc", {"versionExtractionRegEx": r"\d+"})
        self.assertEqual(version, "abc")
        self.assertIsNotNone(warning)

    def test_invalid_regex_warns(self) -> None:
        version, warning = live_test._extract_version("abc", {"versionExtractionRegEx": "("})
        self.assertEqual(version, "abc")
        self.assertIn("versionExtractionRegEx error", warning)


class ApkIndexTest(unittest.TestCase):
    def test_out_of_bounds_index_warns(self) -> None:
        self.assertIsNotNone(live_test._check_apk_index(make_app(preferredApkIndex=2), 2))

    def test_missing_index_defaults_to_zero(self) -> None:
        self.assertIsNone(live_test._check_apk_index(make_app(), 1))


class LinkExtractionTest(unittest.TestCase):
    def test_resolves_relative_links(self) -> None:
        html = '<a href="/dl/app.apk">x</a>'
        self.assertEqual(live_test._extract_links(html, "https://example.com/page"), ["https://example.com/dl/app.apk"])

    def test_falls_back_to_urls_in_text(self) -> None:
        body = '{"url": "https://example.com/app.apk"}'
        self.assertIn("https://example.com/app.apk", live_test._extract_links(body, "https://example.com"))


if __name__ == "__main__":
    unittest.main()


class HostBlockedTest(unittest.TestCase):
    def _app(self, **settings) -> dict:
        app = make_app(url="https://example.com/downloads", additionalSettings=settings)
        del app["overrideSource"]
        return app

    def _test(self, error: Exception) -> object:
        with mock.patch.object(live_test, "fetch", side_effect=error):
            return live_test.test_app(self._app())

    def _forbidden(self) -> HTTPError:
        return HTTPError("https://example.com/downloads", 403, "Forbidden", {}, None)

    def test_a_403_is_a_warning_not_a_failure(self) -> None:
        result = self._test(self._forbidden())
        self.assertTrue(result.passed)
        self.assertIsNone(result.error)
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("403", result.warnings[0])

    def test_a_403_on_an_intermediate_link_is_a_warning(self) -> None:
        app = make_app(
            url="https://example.com/downloads",
            overrideSource="HTML",
            additionalSettings={"intermediateLink": [{"customLinkFilterRegex": "next"}]},
        )
        with mock.patch.object(live_test, "fetch", side_effect=self._forbidden()):
            result = live_test.test_app(app)
        self.assertTrue(result.passed)
        self.assertIn("403", result.warnings[0])

    def test_other_http_errors_still_fail(self) -> None:
        error = HTTPError("https://example.com/downloads", 404, "Not Found", {}, None)
        result = self._test(error)
        self.assertFalse(result.passed)
        self.assertIn("Failed to fetch final URL", result.error)
