"""Property tests: each class guards a bug that was fixed once, over generated inputs."""

import copy
import importlib
import itertools
import json
import random
import re
import string
import unittest
import urllib.parse
from unittest import mock
from urllib.error import HTTPError, URLError

import http_client
import pack
import utils
from constants import (
    APP_FIELD_DEFAULTS,
    CATEGORIES,
    DEPRECATED_SETTINGS_KEYS,
    LINK_OMITTABLE_SETTINGS,
    LINK_OMITTABLE_VALUES,
    OBTAINIUM_LINK_FIELDS,
    OBTAINIUM_SCHEME,
    PICKS_CATEGORY,
    REDIRECT_URL,
    SETTINGS_SCHEMA,
    USER_AGENT,
)
from tests.property import for_all, sample, text

live_test = importlib.import_module("test-apps")
release = importlib.import_module("release")
readme = importlib.import_module("generate-readme")
validate = importlib.import_module("validate-json")

SOURCES = ["GitHub", "Codeberg", "HTML", "GitLab", "DirectAPKLink", None]
SMALL_ALPHABET = "abc"


def _setting_value(rng: random.Random, default: object) -> object:
    if isinstance(default, bool):
        return rng.random() < 0.5
    if isinstance(default, str):
        return rng.choice(["", default, text(rng, string.ascii_letters + string.digits + "._-", 1, 8)])
    if isinstance(default, list):
        return rng.choice([[], copy.deepcopy(default)])
    return default


def _settings(rng: random.Random, source: str | None) -> dict:
    keys = [key for key, defn in SETTINGS_SCHEMA.items() if source is None or source in defn.sources]
    return {key: _setting_value(rng, SETTINGS_SCHEMA[key].default) for key in sample(rng, keys, 8)}


def _app(rng: random.Random, alphabet: str = string.ascii_lowercase) -> dict:
    source = rng.choice(SOURCES)
    app = {
        "id": f"com.{text(rng, alphabet, 1, 3)}",
        "url": f"https://github.com/{text(rng, alphabet, 1, 3)}/{text(rng, alphabet, 1, 3)}",
        "author": text(rng, string.ascii_letters, 1, 6),
        "name": rng.choice(string.ascii_letters) + text(rng),
        "additionalSettings": _settings(rng, source),
        "categories": sample(rng, CATEGORIES, 3) or ["Emulator"],
    }
    if source:
        app["overrideSource"] = source
    if rng.random() < 0.3:
        app["preferredApkIndex"] = rng.randint(0, 2)
    if rng.random() < 0.3:
        app["allowIdChange"] = rng.random() < 0.5
    if rng.random() < 0.3:
        app["meta"] = {"nameOverride": rng.choice(string.ascii_letters) + text(rng), "excludeFromExport": True}
    return app


class TimeoutRetryProperty(unittest.TestCase):
    """68d3452, f99278f: one timeout failed a fetch; other errors must not be retried."""

    OUTCOMES = (
        TimeoutError(),
        URLError(TimeoutError()),
        URLError(ConnectionResetError()),
        HTTPError("https://example.com", 404, "Not Found", {}, None),
        "ok",
    )

    def _check(self, outcomes: list) -> None:
        delays = http_client.TIMEOUT_RETRY_DELAYS_SECONDS
        timeouts = 0
        for outcome in outcomes:
            if outcome == "ok" or not http_client._is_timeout(outcome) or timeouts == len(delays):
                break
            timeouts += 1
        attempts = timeouts + 1
        final = outcomes[attempts - 1]
        side_effects = [http_client.Response(b"", {}, "") if o == "ok" else o for o in outcomes]
        with (
            mock.patch.object(http_client.time, "sleep") as sleep,
            mock.patch.object(http_client, "_read_response", side_effect=side_effects) as read,
        ):
            if final == "ok":
                http_client.fetch("https://example.com")
            else:
                with self.assertRaises(type(final)):
                    http_client.fetch("https://example.com")
        self.assertEqual(read.call_count, attempts)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], list(delays[:timeouts]))

    def test_only_timeouts_are_retried_with_backoff(self) -> None:
        def generate(rng: random.Random) -> list:
            return [rng.choice(self.OUTCOMES) for _ in range(rng.randint(0, 5))] + ["ok"]

        for_all(self, generate, self._check)


class VersionExtractionProperty(unittest.TestCase):
    """9a99376: empty matchGroupToUse must use the whole match, and $N follows Obtainium, not Match.expand."""

    TEMPLATES = (
        None,
        "",
        " ",
        "0",
        "1",
        "2",
        " 1 ",
        "$0",
        "$1",
        "$2.$1",
        "$1$10",
        "v-$1",
        "\\$1",
        "literal",
        "$9",
        "\\1",
    )
    PATTERNS = (r"([0-9]+)", r"([0-9]+)?", r"[0-9]*", r"\d+", r"([a-z]+)-([0-9]+)", r"([0-9]+)-([0-9]+)-([0-9]+)")

    def _generate(self, rng: random.Random) -> tuple[str, str | None, str]:
        parts = [rng.choice(["v", "", "rc-"]) + "-".join(str(rng.randint(0, 99)) for _ in range(rng.randint(1, 3)))]
        parts += [rng.choice(["x", "\u0661\u0662", ".apk", "beta"]) for _ in range(rng.randint(0, 2))]
        rng.shuffle(parts)
        return rng.choice(self.PATTERNS), rng.choice(self.TEMPLATES), " ".join(parts)

    def _expected(self, pattern: str, template: str | None, subject: str) -> str | None:
        """A direct port of Obtainium's extractVersion; None where Obtainium throws."""
        matches = list(re.finditer(pattern, subject, re.ASCII))
        if not matches:
            return None
        last = matches[-1]
        output = (template or "").strip() or "0"
        if re.fullmatch(r"[0-9]+", output):
            output = f"${output}"
        numbers = re.findall(r"\$[0-9]+", output)
        if not numbers or any(int(n[1:]) > last.re.groups for n in numbers):
            return None
        for number in numbers:
            if f"\\{number}" in output:
                output = output.replace(f"\\{number}", number)
            else:
                output = output.replace(number, last.group(int(number[1:])) or "")
        return output or None

    def _check(self, case: tuple[str, str | None, str]) -> None:
        pattern, template, subject = case
        settings = {"versionExtractionRegEx": pattern, "matchGroupToUse": template}
        version, warning = live_test._extract_version(subject, settings)
        expected = self._expected(pattern, template, subject)
        if expected is None:
            self.assertEqual(version, subject)
            self.assertIsNotNone(warning)
        else:
            self.assertEqual((version, warning), (expected, None))

    def test_matches_obtainium_extract_version(self) -> None:
        for_all(self, self._generate, self._check)


class AlphanumericOrderProperty(unittest.TestCase):
    """Link sorting must mirror Obtainium's compareAlphaNumeric: ASCII digits only, and a consistent order."""

    ALPHABET = "ab.-/_" + "0123456789" + "²٣"

    def test_compare_is_an_order(self) -> None:
        def generate(rng: random.Random) -> tuple[str, str, str]:
            return tuple(text(rng, self.ALPHABET, 0, 8) for _ in range(3))

        def check(case: tuple[str, str, str]) -> None:
            a, b, c = case
            compare = live_test._compare_alphanumeric
            self.assertEqual(compare(a, a), 0)
            self.assertEqual(compare(a, b), -compare(b, a))
            if compare(a, b) <= 0 and compare(b, c) <= 0:
                self.assertLessEqual(compare(a, c), 0)

        for_all(self, generate, check)

    def test_non_ascii_digits_sort_as_text(self) -> None:
        def check(case: tuple[str, str]) -> None:
            a, b = case
            self.assertEqual(live_test._compare_alphanumeric(a, b), (a > b) - (a < b))

        def generate(rng: random.Random) -> tuple[str, str]:
            return text(rng, "ab²٣", 1, 6), text(rng, "ab²٣", 1, 6)

        for_all(self, generate, check)

    def test_sort_keeps_every_link(self) -> None:
        def generate(rng: random.Random) -> tuple[list[str], bool, bool, bool]:
            links = [f"https://x.org/{text(rng, self.ALPHABET, 0, 6)}/app{text(rng, self.ALPHABET, 0, 6)}.apk"]
            links += [f"https://x.org/{text(rng, self.ALPHABET, 0, 8)}" for _ in range(rng.randint(0, 6))]
            return links, rng.random() < 0.3, rng.random() < 0.3, rng.random() < 0.3

        def check(case: tuple[list[str], bool, bool, bool]) -> None:
            links, skip, reverse, last_segment = case
            result = live_test._sort_links(list(links), skip, reverse, last_segment)
            self.assertEqual(sorted(result), sorted(links))
            if skip:
                self.assertEqual(result, links)
                return
            keys = [link.rstrip("/").rsplit("/", 1)[-1] if last_segment else link for link in result]
            direction = 1 if reverse else -1
            for before, after in itertools.pairwise(keys):
                self.assertNotEqual(live_test._compare_alphanumeric(before, after), -direction)

        for_all(self, generate, check)


class MovedAppProperty(unittest.TestCase):
    """08d5993: an app whose file moved but kept its id, URL or name is one update, not a remove plus an add."""

    def _generate(self, rng: random.Random) -> tuple[list[dict], list[dict]]:
        def app() -> dict:
            return {field: text(rng, SMALL_ALPHABET, 1, 1) for field in ("id", "url", "name")}

        return [app() for _ in range(rng.randint(0, 5))], [app() for _ in range(rng.randint(0, 5))]

    def _check(self, case: tuple[list[dict], list[dict]]) -> None:
        added, removed = case
        added_left, moved, removed_left = release.pair_moved_apps(added, removed)
        self.assertEqual(len(added), len(added_left) + len(moved))
        self.assertEqual(len(removed), len(removed_left) + len(moved))
        self.assertCountEqual([id(a) for a in added_left + [new for _, new in moved]], [id(a) for a in added])
        self.assertCountEqual([id(a) for a in removed_left + [old for old, _ in moved]], [id(a) for a in removed])
        for old, new in moved:
            self.assertTrue(any(old[field] == new[field] for field in ("id", "url", "name")))
        for field in ("id", "url", "name"):
            for old in removed_left:
                unique_added = [a for a in added_left if a[field] == old[field]]
                unique_removed = [r for r in removed_left if r[field] == old[field]]
                self.assertFalse(
                    len(unique_added) == 1 and len(unique_removed) == 1,
                    f"{old} still has a unique {field} match in {added_left}",
                )

    def test_pairs_every_unique_match(self) -> None:
        for_all(self, self._generate, self._check)

    def test_each_field_pass_finishes_before_the_next(self) -> None:
        old_x = {"id": "x", "url": "u1", "name": "a"}
        old_y = {"id": "y", "url": "u2", "name": "b"}
        new_url_u1 = {"id": "y", "url": "u1", "name": "c"}
        new_id_y = {"id": "y", "url": "v", "name": "d"}
        new_url_u2 = {"id": "z", "url": "u2", "name": "e"}
        _, moved, _ = release.pair_moved_apps([new_url_u1, new_id_y, new_url_u2], [old_x, old_y])
        self.assertEqual(moved, [(old_x, new_url_u1), (old_y, new_url_u2)])


class ContributorCreditProperty(unittest.TestCase):
    """08d5993: only real GitHub logins become @mentions, and a trailing (#N) becomes the PR credit."""

    LOCAL_CHARS = string.ascii_letters + string.digits + "-_.+[]"

    def test_usernames_are_valid_logins(self) -> None:
        def generate(rng: random.Random) -> str:
            domain = rng.choice([release.GITHUB_NOREPLY_SUFFIX, "@example.com"])
            return text(rng, self.LOCAL_CHARS, 0, 12) + domain

        def check(email: str) -> None:
            username = release.extract_github_username(email)
            if not email.endswith(release.GITHUB_NOREPLY_SUFFIX):
                self.assertIsNone(username)
            if username is not None:
                self.assertRegex(username, release.GITHUB_USERNAME)
                self.assertFalse(username.isdigit())

        for_all(self, generate, check)

    def test_noreply_login_round_trips(self) -> None:
        def generate(rng: random.Random) -> tuple[str, str]:
            return str(rng.randint(1, 10**8)), text(rng, string.ascii_letters + string.digits + "-", 1, 10)

        def check(case: tuple[str, str]) -> None:
            user_id, login = case
            email = f"{user_id}+{login}{release.GITHUB_NOREPLY_SUFFIX}"
            self.assertEqual(release.extract_github_username(email), release.valid_github_username(login))

        for_all(self, generate, check)

    def test_trailing_pr_becomes_credit(self) -> None:
        def generate(rng: random.Random) -> tuple[str, int | None]:
            return text(rng, string.ascii_letters + " :", 1, 20), rng.choice([None, rng.randint(1, 999)])

        def check(case: tuple[str, int | None]) -> None:
            subject, pull = case
            full_subject = subject if pull is None else f"{subject} (#{pull})"
            line = release.summary_line("a" * 40, "Name", "a@example.com", full_subject, {}, {})
            self.assertTrue(line.startswith("- "))
            if pull is not None:
                self.assertTrue(line.endswith(f" #{pull}"))
                self.assertNotIn(f"(#{pull})", line)

        for_all(self, generate, check)


class ChangesTableProperty(unittest.TestCase):
    """3165445: a removed app must not look installable in the release notes."""

    def test_removed_rows_have_no_install_link(self) -> None:
        def generate(rng: random.Random) -> list[list[dict]]:
            return [[_app(rng) for _ in range(rng.randint(0, 3))] for _ in range(3)]

        def check(groups: list[list[dict]]) -> None:
            added, changed, removed = groups
            table = release.generate_changes_table(added, changed, removed, "v1.0.0")
            if not any(groups):
                self.assertEqual(table, "")
                return
            rows = [line for line in table.splitlines() if line.startswith("| [")]
            self.assertEqual(len(rows), sum(map(len, groups)))
            for row in rows:
                install = row.split(" | ")[1]
                self.assertEqual(install == "-", row.endswith("| Removed |"))
            links = [line for line in table.splitlines() if line.startswith("[") and "]: " in line]
            self.assertEqual(len(links), 1 + len(added) + len(changed))
            row_names = [re.match(r"\| \[(.*?)\]\(", row).group(1).lower() for row in rows]
            self.assertEqual(row_names, sorted(row_names))

        for_all(self, generate, check, runs=100)


class ReadmeOrderProperty(unittest.TestCase):
    """b3458bd: category tables sort by display name ignoring case, and list each app once per category."""

    def test_rows_sorted_ignoring_case(self) -> None:
        def generate(rng: random.Random) -> list[dict]:
            return [_app(rng) for _ in range(rng.randint(1, 8))]

        def check(apps: list[dict]) -> None:
            tables = readme.generate_category_tables(apps, "https://x.org")
            for category in {c for app in apps for c in app["categories"] if c != PICKS_CATEGORY}:
                section = tables.split(f"### {category}\n", 1)[1].split("\n\n", 1)[0]
                names = re.findall(r"\| \[([^\]]*)\]\(", section)
                expected = [utils.get_display_name(a) for a in apps if category in a["categories"]]
                self.assertEqual(names, sorted(expected, key=str.lower))
            self.assertNotIn(f"### {PICKS_CATEGORY}", tables)

        for_all(self, generate, check, runs=100)


class ExportProperty(unittest.TestCase):
    """a227c61: the release JSON must never carry the project-only meta, and must restore every default."""

    def test_export_is_obtainium_import_form(self) -> None:
        def check(app: dict) -> None:
            before = copy.deepcopy(app)
            exported = utils.export_app(app)
            self.assertEqual(app, before)
            self.assertNotIn("meta", exported)
            for key, default in APP_FIELD_DEFAULTS.items():
                self.assertEqual(exported[key], app.get(key, default))
            settings = json.loads(exported["additionalSettings"])
            self.assertEqual(settings, utils.hydrate_settings(app["additionalSettings"], app.get("overrideSource")))

        for_all(self, _app, check)


class DeepLinkProperty(unittest.TestCase):
    """80f0fa8, 6af6ba4, fa7d454, a04fa63, 9fb092f: links keep every field Obtainium needs on the current domain."""

    def _decode(self, link: str) -> dict:
        prefix = f"{REDIRECT_URL}?r={OBTAINIUM_SCHEME}"
        self.assertTrue(link.startswith(prefix))
        return json.loads(urllib.parse.unquote(link[len(prefix) :]))

    def test_link_payload_round_trips(self) -> None:
        def check(app: dict) -> None:
            payload = self._decode(utils.make_obtainium_link(app))
            exported = utils.export_app(app)
            expected_keys = [key for key in OBTAINIUM_LINK_FIELDS if exported.get(key) is not None]
            self.assertEqual(list(payload), expected_keys)
            for key in expected_keys:
                if key != "additionalSettings":
                    self.assertEqual(payload[key], exported[key])
            full = json.loads(exported["additionalSettings"])
            kept = json.loads(payload["additionalSettings"])
            self.assertEqual(list(kept), [key for key in full if key in kept])
            for key, value in full.items():
                if key in kept:
                    self.assertEqual(kept[key], value)
                else:
                    self.assertIn(key, LINK_OMITTABLE_SETTINGS)
                    self.assertTrue(any(value == v and type(value) is type(v) for v in LINK_OMITTABLE_VALUES))

        for_all(self, _app, check)

    def test_redirect_is_current_https_page(self) -> None:
        redirect = urllib.parse.urlparse(REDIRECT_URL)
        self.assertEqual(
            (redirect.scheme, redirect.netloc, redirect.path), ("https", "apps.obtainium.imranr.dev", "/redirect")
        )


class NormalizeProperty(unittest.TestCase):
    """Normalizing twice changes nothing, and file names stay plain kebab-case."""

    def test_normalize_is_idempotent_and_lossless(self) -> None:
        def check(app: dict) -> None:
            once = pack.normalize_app(copy.deepcopy(app))
            self.assertEqual(pack.normalize_app(copy.deepcopy(once)), once)
            self.assertEqual(utils.export_app(once), utils.export_app(app))

        for_all(self, _app, check)

    def test_slug_is_kebab_case_and_stable(self) -> None:
        def check(app: dict) -> None:
            slug = pack.app_slug(app)
            self.assertRegex(slug, r"^([a-z0-9]+(-[a-z0-9]+)*)?$")
            if slug:
                self.assertEqual(pack.app_slug({"name": slug}), slug)

        for_all(self, _app, check)


class DeprecatedKeyProperty(unittest.TestCase):
    """9c9cbe0: deprecated Obtainium keys warn with their replacement and never error."""

    def test_deprecated_keys_warn_not_error(self) -> None:
        def generate(rng: random.Random) -> dict:
            app = _app(rng)
            app["meta"] = {}
            for key in sample(rng, list(DEPRECATED_SETTINGS_KEYS), 3):
                app["additionalSettings"][key] = rng.random() < 0.5
            return app

        def check(app: dict) -> None:
            clean = copy.deepcopy(app)
            for key in DEPRECATED_SETTINGS_KEYS:
                clean["additionalSettings"].pop(key, None)
            errors, warnings = validate._validate_additional_settings(app, "app")
            clean_errors, _ = validate._validate_additional_settings(clean, "app")
            self.assertEqual(errors, clean_errors)
            for key, replacement in DEPRECATED_SETTINGS_KEYS.items():
                warned = any(f"'{key}'" in w and f"'{replacement}'" in w for w in warnings)
                self.assertEqual(warned, key in app["additionalSettings"])

        for_all(self, generate, check)


class PackDataProperty(unittest.TestCase):
    """Data fixes that a rule over every app would have caught: 5f6600b, aa37faf, 49cd33d, 1474a38, 9c9cbe0."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.apps = pack.load_apps()

    def test_forge_urls_are_owner_and_repo_only(self) -> None:
        for app in self.apps:
            source = app.get("overrideSource")
            if source in ("GitHub", "Codeberg", "GitLab"):
                parsed = urllib.parse.urlparse(app["url"])
                segments = [p for p in parsed.path.split("/") if p and p != "-"]
                self.assertNotIn("releases", segments, app["url"])
                if source == "GitLab":
                    self.assertGreaterEqual(len(segments), 2, app["url"])
                else:
                    self.assertEqual(len(segments), 2, app["url"])
                self.assertFalse(parsed.query, app["url"])

    def test_forge_source_matches_url_host(self) -> None:
        for app in self.apps:
            detected = utils.detect_source_from_url(app["url"])
            if detected and app.get("overrideSource") in ("GitHub", "Codeberg", "GitLab"):
                self.assertEqual(app["overrideSource"], detected, app["name"])

    def test_user_agent_is_exactly_obtainium(self) -> None:
        for app in self.apps:
            settings = utils.hydrate_settings(utils.get_additional_settings(app), utils.effective_source(app))
            for header in settings.get("requestHeader", []):
                key, _, value = header["requestHeader"].partition(": ")
                if key.lower() == "user-agent":
                    self.assertEqual(value, USER_AGENT, app["name"])

    def test_no_deprecated_keys_are_stored(self) -> None:
        for app in self.apps:
            self.assertFalse(set(utils.get_additional_settings(app)) & set(DEPRECATED_SETTINGS_KEYS), app["name"])


if __name__ == "__main__":
    unittest.main()
