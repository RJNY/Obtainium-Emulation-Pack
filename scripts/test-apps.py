#!/usr/bin/env python3
"""Live validation that app configs can resolve to downloadable APKs.

Set GITHUB_TOKEN in .env or environment to avoid API rate limits.
"""

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from functools import cmp_to_key
from html.parser import HTMLParser
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote, urljoin, urlparse

from help_formatter import StyledHelpFormatter
from http_client import fetch, fetch_json, github_headers
from pack import PackError, load_apps
from utils import effective_source, get_additional_settings, hydrate_settings, load_dotenv, parse_owner_repo

MAX_RELEASES_TO_CHECK = 100
APK_EXTENSIONS = (".apk", ".xapk")
MAX_DISPLAYED_APK_URLS = 3
MAX_DISPLAYED_APKS = 10
DEFAULT_JOBS = 32

repo_status_pool = ThreadPoolExecutor(max_workers=DEFAULT_JOBS)


URL_IN_TEXT_RE = re.compile(
    r"(?:(?:http|https|ftp)://)"
    r"(?:\S+(?::\S*)?@)?"
    r"(?:"
    r"(?:(?:[1-9]\d?|1\d\d|2[01]\d|22[0-3])"
    r"(?:\.(?:1?\d{1,2}|2[0-4]\d|25[0-5])){2}"
    r"(?:\.(?:[0-9]\d?|1\d\d|2[0-4]\d|25[0-4]))|"
    r"(?:(?:[a-z\u00a1-\uffff0-9]+-?)*[a-z\u00a1-\uffff0-9]+)"
    r"(?:\.(?:[a-z\u00a1-\uffff0-9]+-?)*[a-z\u00a1-\uffff0-9]+)*"
    r"(?:\.(?:[a-z\u00a1-\uffff]{2,}))"
    r")|localhost)"
    r"(?::\d{2,5})?"
    r"(?:(/|\?|#)[^\s]*)?",
    re.IGNORECASE,
)


class LinkExtractor(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            for name, value in attrs:
                if name == "href" and value:
                    self.links.append(urljoin(self.base_url, value))


def _collect_json_strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, list):
        strings: list[str] = []
        for item in obj:
            strings.extend(_collect_json_strings(item))
        return strings
    if isinstance(obj, dict):
        strings = []
        for value in obj.values():
            strings.extend(_collect_json_strings(value))
        return strings
    return []


def _extract_urls_from_text(text: str, base_url: str) -> list[str]:
    return [urljoin(base_url, match.group(0)) for match in URL_IN_TEXT_RE.finditer(text)]


def _extract_links_outside_tags(body: str, base_url: str) -> list[str]:
    try:
        json_strings = _collect_json_strings(json.loads(body))
        links = _extract_urls_from_text("\n".join(json_strings), base_url)
        if links:
            return links
        absolutized = "\n".join(urljoin(base_url, s) for s in json_strings)
        links = _extract_urls_from_text(absolutized, base_url)
        if links:
            return links
    except json.JSONDecodeError:
        pass
    return _extract_urls_from_text(body, base_url)


def _extract_links(
    html_body: str,
    base_url: str,
    match_links_outside_a_tags: bool = False,
) -> list[str]:
    parser = LinkExtractor(base_url)
    parser.feed(html_body)
    if parser.links and not match_links_outside_a_tags:
        return parser.links
    if parser.links and match_links_outside_a_tags:
        return _extract_urls_from_text(html_body, base_url)
    return _extract_links_outside_tags(html_body, base_url)


def _filter_links_by_regex(links: list[str], regex: str) -> list[str]:
    pattern = re.compile(regex)
    return [link for link in links if pattern.search(link)]


def _filter_links_by_extension(links: list[str]) -> list[str]:
    return [link for link in links if link.lower().endswith(APK_EXTENSIONS)]


def _is_ascii_digit(s: str) -> bool:
    """Obtainium's _isDigit: only 0-9 count, so a superscript or Arabic digit sorts as text."""
    return "0" <= s[:1] <= "9"


def _split_alphanumeric(s: str) -> list[str]:
    if not s:
        return []
    parts: list[str] = []
    buf = [s[0]]
    is_numeric = _is_ascii_digit(s[0])
    for ch in s[1:]:
        current_is_numeric = _is_ascii_digit(ch)
        if current_is_numeric == is_numeric:
            buf.append(ch)
        else:
            parts.append("".join(buf))
            buf = [ch]
            is_numeric = current_is_numeric
    parts.append("".join(buf))
    return parts


def _compare_alphanumeric(a: str, b: str) -> int:
    """Mirrors Obtainium compareAlphaNumeric for ASCII and BMP text (numeric runs compared as ints)."""
    a_parts = _split_alphanumeric(a)
    b_parts = _split_alphanumeric(b)
    for a_part, b_part in zip(a_parts, b_parts, strict=False):
        a_is_number = _is_ascii_digit(a_part)
        b_is_number = _is_ascii_digit(b_part)
        if a_is_number and b_is_number:
            cmp = (int(a_part) > int(b_part)) - (int(a_part) < int(b_part))
            if cmp:
                return cmp
        elif not a_is_number and not b_is_number:
            if a_part < b_part:
                return -1
            if a_part > b_part:
                return 1
        else:
            return 1 if a_is_number else -1
    return (len(a_parts) > len(b_parts)) - (len(a_parts) < len(b_parts))


def _sort_links(
    links: list[str],
    skip_sort: bool = False,
    reverse_sort: bool = False,
    sort_by_last_segment: bool = False,
) -> list[str]:
    if skip_sort:
        return links

    def sort_key(url: str) -> str:
        if sort_by_last_segment:
            segments = [s for s in url.split("/") if s]
            return segments[-1] if segments else url
        return url

    result = sorted(links, key=cmp_to_key(lambda a, b: _compare_alphanumeric(sort_key(a), sort_key(b))))
    if reverse_sort:
        result.reverse()
    return result


def _format_filter_context(**filters: str) -> str:
    """Build a diagnostic string of active filters, e.g. ', apkFilter=foo, titleFilter=bar'."""
    parts = [f", {name}={value}" for name, value in filters.items() if value]
    return "".join(parts)


def _apply_apk_filter(urls: list[str], settings: dict[str, Any]) -> list[str]:
    apk_filter = settings.get("apkFilterRegEx", "")
    if not apk_filter or not urls:
        return urls
    pattern = re.compile(apk_filter)
    if settings.get("invertAPKFilter", False):
        return [u for u in urls if not pattern.search(u)]
    return [u for u in urls if pattern.search(u)]


def _replace_match_groups(match: re.Match, group_string: str) -> str | None:
    """Replicate Obtainium's replaceMatchGroupsInString: $N is a group, and \\$N stays a literal $N."""
    if re.fullmatch(r"[0-9]+", group_string):
        group_string = f"${group_string}"
    tokens = re.findall(r"\$[0-9]+", group_string)
    if not tokens:
        return None
    result = group_string
    for token in tokens:
        group = match.group(int(token[1:])) or ""
        escaped = f"\\{token}"
        result = result.replace(escaped, token) if escaped in result else result.replace(token, group)
    return result


def _last_match(regex: str, text: str) -> re.Match | None:
    """Obtainium versions from the last match, not the first. Dart regexes are ASCII-only, like re.ASCII."""
    matches = list(re.finditer(regex, text, re.ASCII))
    return matches[-1] if matches else None


def _extract_version(raw_version: str, settings: dict[str, Any]) -> tuple[str, str | None]:
    """Apply versionExtractionRegEx. Returns (version, warning_or_none) where Obtainium would fail instead."""
    regex_str = settings.get("versionExtractionRegEx", "")
    if not regex_str or not raw_version:
        return raw_version, None
    try:
        match = _last_match(regex_str, raw_version)
        if not match:
            return raw_version, "versionExtractionRegEx does not match"
        version = _replace_match_groups(match, (settings.get("matchGroupToUse") or "").strip() or "0")
    except re.error as e:
        return raw_version, f"versionExtractionRegEx error: {e}"
    except IndexError:
        return raw_version, "matchGroupToUse names a group versionExtractionRegEx does not have"
    if not version:
        return raw_version, "matchGroupToUse produced no result"
    return version, None


def _check_apk_index(app: dict[str, Any], apk_count: int) -> str | None:
    """Returns a warning string if preferredApkIndex is out of bounds."""
    index = app.get("preferredApkIndex", 0)
    if apk_count > 0 and index >= apk_count:
        return f"preferredApkIndex={index} but only {apk_count} APKs found"
    return None


def _finalize_success(
    result: "TestResult",
    app: dict[str, Any],
    version: str | None,
    apk_urls: list[str],
) -> None:
    index_warning = _check_apk_index(app, len(apk_urls))
    if index_warning:
        result.warnings.append(index_warning)
    result.passed = True
    result.version = version
    result.apk_count = len(apk_urls)
    result.apk_urls = apk_urls
    result.preferred_apk_index = app.get("preferredApkIndex", 0)


@dataclass
class TestResult:
    app_name: str
    app_id: str
    source: str
    url: str
    passed: bool = False
    version: str | None = None
    apk_count: int = 0
    apk_urls: list[str] = field(default_factory=list)
    preferred_apk_index: int = 0
    error: str | None = None
    warnings: list[str] = field(default_factory=list)
    repo_warnings: list[str] = field(default_factory=list)
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _collect_apks_from_assets(assets: list[dict], settings: dict[str, Any]) -> list[str]:
    """Extract APK download URLs from a GitHub/Codeberg release's asset list."""
    urls = []
    for asset in assets:
        name = asset.get("name", "").lower()
        dl_url = asset.get("browser_download_url", "")
        if name.endswith(APK_EXTENSIONS) or (name.endswith(".zip") and settings.get("includeZips", False)):
            urls.append(dl_url)
    return urls


def _find_release_with_apks(
    releases: list[dict],
    settings: dict[str, Any],
    title_filter: re.Pattern | None = None,
    notes_filter: re.Pattern | None = None,
) -> tuple[dict | None, list[str]]:
    """Walk releases and return the first one with matching APK assets.

    Returns (target_release, filtered_apk_urls). For track-only apps,
    falls back to any release with a tag_name even if no APKs found.
    """
    include_prereleases = settings.get("includePrereleases", False)
    track_only = settings.get("trackOnly", False)
    fallback = settings.get("fallbackToOlderReleases", True)

    for release in releases:
        if release.get("draft", False):
            continue
        if release.get("prerelease", False) and not include_prereleases:
            continue

        if title_filter:
            name = release.get("name", "") or ""
            if not title_filter.search(name):
                continue
        if notes_filter:
            body = release.get("body", "") or ""
            if not notes_filter.search(body):
                continue

        apk_urls = _collect_apks_from_assets(release.get("assets", []), settings)
        apk_urls = _apply_apk_filter(apk_urls, settings)

        if not apk_urls and not track_only:
            if fallback:
                continue
            break

        return release, apk_urls

    # Track-only fallback: any release with a version tag
    if track_only:
        for release in releases:
            if release.get("tag_name"):
                return release, []

    return None, []


def _optional_regex(pattern: str) -> re.Pattern | None:
    return re.compile(pattern) if pattern else None


def _repo_status_warnings(repo_info: dict[str, Any], owner: str, repo: str) -> list[str]:
    """A moved repo still resolves through a redirect, so it only shows up here."""
    warnings = []
    full_name = repo_info.get("full_name") or repo_info.get("path_with_namespace", "")
    if full_name and full_name.lower() != f"{owner}/{repo}".lower():
        warnings.append(f"Repo moved to {full_name}: update url (and author if the owner changed)")
    if repo_info.get("archived"):
        warnings.append("Repo is archived: no new releases expected")
    return warnings


def _fetch_repo_status(
    api_url: str, owner: str, repo: str, headers: dict[str, str] | None, insecure: bool
) -> tuple[list[str], list[str]]:
    """Returns (warnings, repo_warnings) so it can run while the releases list loads."""
    try:
        repo_info = fetch_json(api_url, headers=headers, allow_insecure=insecure).json()
    except Exception as e:
        return [f"Could not check repo status: {e}"], []
    return [], _repo_status_warnings(repo_info, owner, repo)


def _start_repo_status_check(
    api_url: str, owner: str, repo: str, headers: dict[str, str] | None, insecure: bool
) -> Future[tuple[list[str], list[str]]]:
    return repo_status_pool.submit(_fetch_repo_status, api_url, owner, repo, headers, insecure)


def _size_repo_status_pool(workers: int) -> None:
    global repo_status_pool
    repo_status_pool.shutdown(wait=False)
    repo_status_pool = ThreadPoolExecutor(max_workers=workers)


def _apply_repo_status(result: "TestResult", repo_status: Future[tuple[list[str], list[str]]]) -> None:
    warnings, repo_warnings = repo_status.result()
    result.warnings.extend(warnings)
    result.repo_warnings.extend(repo_warnings)


def test_github(app: dict[str, Any], settings: dict[str, Any]) -> TestResult:
    result = TestResult(app["name"], app["id"], "GitHub", app["url"])
    insecure = settings.get("allowInsecure", False)

    try:
        owner, repo, _ = parse_owner_repo(app["url"])
    except ValueError as e:
        result.error = str(e)
        return result

    api_url = f"https://api.github.com/repos/{owner}/{repo}/releases?per_page={MAX_RELEASES_TO_CHECK}"
    repo_api_url = f"https://api.github.com/repos/{owner}/{repo}"
    repo_status = _start_repo_status_check(repo_api_url, owner, repo, github_headers(), insecure)

    try:
        response = fetch_json(api_url, headers=github_headers(), allow_insecure=insecure)
        releases = response.json()
    except Exception as e:
        result.error = f"GitHub API error: {e}"
        if "403" in str(e) or "rate" in str(e).lower():
            result.error += " (rate limited - set GITHUB_TOKEN env var)"
        repo_status.cancel()
        return result

    remaining = response.headers.get("x-ratelimit-remaining", "")
    if remaining and int(remaining) < 10:
        result.warnings.append(f"GitHub API rate limit low: {remaining} remaining")

    _apply_repo_status(result, repo_status)

    if not releases:
        result.error = "No releases found"
        return result

    title_str = settings.get("filterReleaseTitlesByRegEx", "")
    title_regex = _optional_regex(title_str)
    notes_regex = _optional_regex(settings.get("filterReleaseNotesByRegEx", ""))

    target, apk_urls = _find_release_with_apks(releases, settings, title_filter=title_regex, notes_filter=notes_regex)

    if not target:
        prerelease_state = "on" if settings.get("includePrereleases", False) else "off"
        context = _format_filter_context(
            titleFilter=title_str,
            apkFilter=settings.get("apkFilterRegEx", ""),
        )
        result.error = (
            f"No releases with matching APK assets found "
            f"(checked {len(releases)} releases, prereleases={prerelease_state}{context})"
        )
        return result

    return _finalize_release(result, app, settings, target, apk_urls)


def _finalize_release(
    result: TestResult, app: dict[str, Any], settings: dict[str, Any], release: dict, apk_urls: list[str]
) -> TestResult:
    version, warning = _extract_version(release.get("tag_name", "") or release.get("name", ""), settings)
    if warning:
        result.warnings.append(warning)
    _finalize_success(result, app, version, apk_urls)
    return result


def test_codeberg(app: dict[str, Any], settings: dict[str, Any]) -> TestResult:
    result = TestResult(app["name"], app["id"], "Codeberg", app["url"])
    insecure = settings.get("allowInsecure", False)

    try:
        owner, repo, host = parse_owner_repo(app["url"])
    except ValueError as e:
        result.error = str(e)
        return result

    api_url = f"https://{host}/api/v1/repos/{owner}/{repo}/releases?limit={MAX_RELEASES_TO_CHECK}"
    repo_api_url = f"https://{host}/api/v1/repos/{owner}/{repo}"
    repo_status = _start_repo_status_check(repo_api_url, owner, repo, None, insecure)

    try:
        releases = fetch_json(api_url, allow_insecure=insecure).json()
    except Exception as e:
        result.error = f"Codeberg API error: {e}"
        repo_status.cancel()
        return result

    _apply_repo_status(result, repo_status)

    if not releases:
        result.error = "No releases found"
        return result

    target, apk_urls = _find_release_with_apks(releases, settings)

    if not target:
        result.error = "No releases with matching APK assets"
        return result

    return _finalize_release(result, app, settings, target, apk_urls)


def _parse_gitlab_project(url: str) -> tuple[str, str]:
    """(host, project path) for a GitLab URL. Subgroups keep every path segment."""
    parsed = urlparse(url)
    parts = [part for part in parsed.path.split("/") if part]
    if "-" in parts:
        parts = parts[: parts.index("-")]
    if len(parts) < 2:
        raise ValueError(f"Cannot parse GitLab project from: {url}")
    return parsed.netloc.lower().removeprefix("www."), "/".join(parts).removesuffix(".git")


def _gitlab_auth_query(settings: dict[str, Any]) -> str:
    creds = settings.get("gitlab-creds", "")
    return f"private_token={creds}" if creds else ""


def _gitlab_release_assets(release: dict) -> list[dict[str, str]]:
    """GitLab release links that are installable APKs, in the GitHub asset shape."""
    assets = []
    for link in (release.get("assets") or {}).get("links") or []:
        name = link.get("name") or ""
        url = link.get("direct_asset_url") or link.get("url") or ""
        if name.lower().endswith(APK_EXTENSIONS) or url.lower().endswith(APK_EXTENSIONS):
            assets.append({"name": name or url.rsplit("/", 1)[-1], "browser_download_url": url})
    return assets


def _gitlab_releases_with_assets(releases: list[dict]) -> list[dict]:
    return [{**release, "assets": _gitlab_release_assets(release)} for release in releases]


def test_gitlab(app: dict[str, Any], settings: dict[str, Any]) -> TestResult:
    result = TestResult(app["name"], app["id"], "GitLab", app["url"])
    insecure = settings.get("allowInsecure", False)

    try:
        host, project_path = _parse_gitlab_project(app["url"])
    except ValueError as e:
        result.error = str(e)
        return result

    auth = _gitlab_auth_query(settings)
    project_api = f"https://{host}/api/v4/projects/{quote(project_path, safe='')}"
    query = "&".join(part for part in (auth, f"per_page={MAX_RELEASES_TO_CHECK}") if part)
    owner, _, repo = project_path.partition("/")
    repo_status = _start_repo_status_check(
        f"{project_api}?{auth}" if auth else project_api, owner, repo, None, insecure
    )

    try:
        releases = fetch_json(f"{project_api}/releases?{query}", allow_insecure=insecure).json()
    except Exception as e:
        result.error = f"GitLab API error: {e}"
        repo_status.cancel()
        return result

    _apply_repo_status(result, repo_status)

    if not isinstance(releases, list):
        result.error = "Unexpected GitLab releases payload"
        return result
    if not releases:
        result.error = "No releases found"
        return result

    target, apk_urls = _find_release_with_apks(_gitlab_releases_with_assets(releases), settings)
    if not target:
        result.error = "No releases with matching APK assets"
        return result

    return _finalize_release(result, app, settings, target, apk_urls)


def _parse_request_headers(settings: dict[str, Any]) -> dict[str, str]:
    headers = {}
    for header_obj in settings.get("requestHeader", []):
        if isinstance(header_obj, dict):
            header_str = header_obj.get("requestHeader", "")
            if ": " in header_str:
                key, val = header_str.split(": ", 1)
                headers[key] = val
    return headers


def _is_forbidden(error: Exception) -> bool:
    """A 403 is the host refusing this client (bot check or rate limit), not a broken app config."""
    return isinstance(error, HTTPError) and error.code == 403


def _host_blocked(result: "TestResult", url: str) -> "TestResult":
    result.passed = True
    result.warnings.append(f"Host answered 403 Forbidden for {url}: could not check, try again later")
    return result


def _follow_intermediate_links(
    start_url: str,
    steps: list[dict],
    headers: dict[str, str],
    allow_insecure: bool = False,
) -> tuple[str, str | None, str | None]:
    """Walk intermediateLink chain. Returns (final_url, error_or_none, blocked_url_or_none)."""
    current_url = start_url
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        try:
            response = fetch(current_url, headers=headers, allow_insecure=allow_insecure)
        except Exception as e:
            if _is_forbidden(e):
                return current_url, None, current_url
            return current_url, f"Failed to fetch intermediate URL ({current_url}): {e}", None

        links = _extract_links(
            response.text(),
            response.url,
            match_links_outside_a_tags=step.get("matchLinksOutsideATags", False),
        )
        step_regex = step.get("customLinkFilterRegex", "")
        if step_regex:
            links = _filter_links_by_regex(links, step_regex)

        links = _sort_links(
            links,
            skip_sort=step.get("skipSort", False),
            reverse_sort=step.get("reverseSort", False),
            sort_by_last_segment=step.get("sortByLastLinkSegment", False),
        )

        if not links:
            return (
                current_url,
                (f"Intermediate link step {i} found no matching links (url={current_url}, regex={step_regex!r})"),
                None,
            )

        current_url = links[-1]  # Obtainium takes the last link after sorting

    return current_url, None, None


def test_html(app: dict[str, Any], settings: dict[str, Any]) -> TestResult:
    result = TestResult(app["name"], app["id"], "HTML", app["url"])
    insecure = settings.get("allowInsecure", False)

    req_headers = _parse_request_headers(settings)
    intermediate_links = settings.get("intermediateLink", [])

    current_url, error, blocked_url = _follow_intermediate_links(
        app["url"], intermediate_links, req_headers, allow_insecure=insecure
    )
    if blocked_url:
        return _host_blocked(result, blocked_url)
    if error:
        result.error = error
        return result

    try:
        response = fetch(current_url, headers=req_headers, allow_insecure=insecure)
    except Exception as e:
        if _is_forbidden(e):
            return _host_blocked(result, current_url)
        result.error = f"Failed to fetch final URL ({current_url}): {e}"
        return result

    body = response.text()
    links = _extract_links(
        body,
        response.url,
        match_links_outside_a_tags=settings.get("matchLinksOutsideATags", False),
    )
    custom_regex = settings.get("customLinkFilterRegex", "")
    apk_links = _filter_links_by_regex(links, custom_regex) if custom_regex else _filter_links_by_extension(links)
    apk_links = _apply_apk_filter(apk_links, settings)
    apk_links = _sort_links(
        apk_links,
        skip_sort=settings.get("skipSort", False),
        reverse_sort=settings.get("reverseSort", False),
        sort_by_last_segment=settings.get("sortByLastLinkSegment", False),
    )

    track_only = settings.get("trackOnly", False)
    if not apk_links and not track_only:
        context = _format_filter_context(
            customLinkFilterRegex=custom_regex,
            apkFilterRegEx=settings.get("apkFilterRegEx", ""),
        )
        result.error = f"No APK links found on page ({current_url}{context}, {len(links)} total links on page)"
        return result

    version = None
    version_regex_str = settings.get("versionExtractionRegEx", "")
    if version_regex_str:
        extract_whole_page = settings.get("versionExtractWholePage", False)
        if extract_whole_page:
            search_text = body
        elif apk_links:
            search_text = apk_links[-1]
        else:
            search_text = ""

        version, warning = _extract_version(search_text, settings)
        if warning:
            result.warnings.append(warning)

    if not version:
        pseudo_method = settings.get("defaultPseudoVersioningMethod", "")
        if pseudo_method:
            version = f"<pseudo:{pseudo_method}>"
        else:
            result.warnings.append("No version extracted (no regex match, no pseudo-method)")

    _finalize_success(result, app, version, apk_links)
    return result


def test_app(app: dict[str, Any]) -> TestResult:
    source = effective_source(app) or "HTML"

    try:
        sparse = get_additional_settings(app)
        settings = hydrate_settings(sparse, source)
    except (json.JSONDecodeError, TypeError):
        result = TestResult(app.get("name", "?"), app.get("id", "?"), source, app.get("url", "?"))
        result.error = "Cannot parse additionalSettings"
        return result

    start = time.monotonic()

    if source == "GitHub":
        result = test_github(app, settings)
    elif source == "Codeberg":
        result = test_codeberg(app, settings)
    elif source == "GitLab":
        result = test_gitlab(app, settings)
    elif source in ("HTML", "DirectAPKLink"):
        result = test_html(app, settings)
    else:
        result = TestResult(app.get("name", "?"), app.get("id", "?"), source, app.get("url", "?"))
        result.passed = True
        result.warnings.append(f"Skipped: source type '{source}' not yet supported")

    result.duration_ms = int((time.monotonic() - start) * 1000)
    return result


def _filename_from_url(url: str) -> str:
    return urlparse(url).path.rsplit("/", 1)[-1] or url


def print_result(
    result: TestResult,
    verbose: bool = False,
    show_apks: bool = False,
) -> None:
    status = "\033[32mPASS\033[0m" if result.passed else "\033[31mFAIL\033[0m"
    version_str = f" {result.version}" if result.version else ""
    apk_str = f" ({result.apk_count} APKs)" if result.apk_count else ""

    print(f"  {status}  {result.app_name}{version_str}{apk_str} [{result.duration_ms}ms]")

    if result.error:
        print(f"         Error: {result.error}")
    for warning in result.warnings + result.repo_warnings:
        print(f"         \033[33mWarn\033[0m: {warning}")
    if show_apks and result.apk_urls:
        filenames = [_filename_from_url(u) for u in result.apk_urls]
        has_dupes = len(set(filenames)) < len(filenames)
        display_urls = result.apk_urls[:MAX_DISPLAYED_APKS]
        for i, url in enumerate(display_urls):
            label = url if has_dupes else filenames[i]
            marker = " \033[36m<-- preferredApkIndex\033[0m" if i == result.preferred_apk_index else ""
            print(f"         [{i}] {label}{marker}")
        remaining = len(result.apk_urls) - MAX_DISPLAYED_APKS
        if remaining > 0:
            print(f"         ... and {remaining} more")
    elif verbose and result.apk_urls:
        for url in result.apk_urls[:MAX_DISPLAYED_APK_URLS]:
            print(f"         APK: {url}")


def _print_json_error(message: str) -> None:
    output = {
        "summary": {"total": 0, "passed": 0, "failed": 0, "warned": 0, "wall_time_ms": 0, "cumulative_time_ms": 0},
        "results": [],
        "error": message,
    }
    print(json.dumps(output, indent=2))


def main() -> int:
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Live-test app configs resolve to downloadable APKs.",
        formatter_class=StyledHelpFormatter,
    )
    parser.add_argument(
        "name",
        nargs="?",
        help="Filter by app name (case-insensitive substring match)",
    )
    parser.add_argument(
        "--id",
        dest="id_filter",
        help="Filter by exact app ID",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show APK download URLs",
    )
    parser.add_argument(
        "--apks",
        action="store_true",
        help="Show numbered APK list with preferredApkIndex marker",
    )
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=DEFAULT_JOBS,
        help=f"Number of parallel workers (default: {DEFAULT_JOBS}, use 1 to test one app at a time)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON (for CI/scripting)",
    )
    args = parser.parse_args()

    name_filter = args.name.lower() if args.name else None
    id_filter = args.id_filter
    verbose = args.verbose
    show_apks = args.apks
    workers = max(args.jobs, 1)
    _size_repo_status_pool(workers)
    json_output = args.json

    try:
        apps = load_apps()
    except PackError as e:
        if json_output:
            _print_json_error(str(e))
        else:
            print(f"Error: {e}")
        return 1

    if id_filter:
        apps = [a for a in apps if a.get("id") == id_filter]
    elif name_filter:
        apps = [a for a in apps if name_filter in a.get("name", "").lower()]

    if not apps:
        if json_output:
            _print_json_error("No apps matched the filter.")
        else:
            print("No apps matched the filter.")
        return 1

    if not json_output:
        has_token = bool(os.environ.get("GITHUB_TOKEN"))
        github_count = sum(1 for a in apps if effective_source(a) == "GitHub")
        if github_count > 0 and not has_token:
            print(
                f"\033[33mNote\033[0m: {github_count} GitHub apps to test, "
                "but GITHUB_TOKEN is not set. You may hit rate limits.\n"
                "  Set it with: export GITHUB_TOKEN=<your_token>\n"
            )

    serial = workers == 1 or len(apps) == 1

    if not json_output:
        mode = "serial" if serial else f"{workers} workers"
        print(f"Testing {len(apps)} app(s) ({mode})...\n")

    wall_start = time.monotonic()

    if serial:
        results = []
        for app in apps:
            result = test_app(app)
            results.append(result)
            if not json_output:
                print_result(result, verbose=verbose, show_apks=show_apks)
    else:
        result_map: dict[int, TestResult] = {}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(test_app, app): i for i, app in enumerate(apps)}
            for future in as_completed(futures):
                result_map[futures[future]] = future.result()
        results = [result_map[i] for i in range(len(apps))]
        if not json_output:
            for result in results:
                print_result(result, verbose=verbose, show_apks=show_apks)

    wall_ms = int((time.monotonic() - wall_start) * 1000)
    passed = sum(1 for r in results if r.passed)
    failed = sum(1 for r in results if not r.passed)
    warned = sum(1 for r in results if r.warnings or r.repo_warnings)
    sum_time = sum(r.duration_ms for r in results)

    if json_output:
        output = {
            "summary": {
                "total": len(results),
                "passed": passed,
                "failed": failed,
                "warned": warned,
                "wall_time_ms": wall_ms,
                "cumulative_time_ms": sum_time,
            },
            "results": [r.to_dict() for r in results],
        }
        print(json.dumps(output, indent=2))
    else:
        print(f"\n{'=' * 60}")
        print(f"Results: {passed} passed, {failed} failed, {warned} with warnings")
        print(f"Time: {wall_ms / 1000:.1f}s wall, {sum_time / 1000:.1f}s cumulative")

        if failed > 0:
            print("\nFailed apps:")
            for r in results:
                if not r.passed:
                    print(f"  - {r.app_name}: {r.error}")

    return 1 if failed > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
