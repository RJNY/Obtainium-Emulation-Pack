"""Validate the app files in src/apps/ against the schema and check for common issues."""

import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from constants import (
    APP_KEY_ORDER,
    BROWSER_USER_AGENT_MARKERS,
    CATEGORIES,
    COMMON_SETTINGS_KEYS,
    DEPRECATED_SETTINGS_KEYS,
    REGEX_SETTINGS_KEYS,
    SETTINGS_SCHEMA,
    SOURCE_SPECIFIC_KEYS,
    USER_AGENT,
    VALID_SOURCES,
)
from pack import PackError, app_path, app_slug, load_app_files, load_pack_settings
from utils import detect_source_from_url, effective_source, get_additional_settings, should_include_app

REQUIRED_FIELDS = {"id", "url", "author", "name"}

VALID_META_KEYS = {
    "excludeFromExport",
    "nameOverride",
    "urlOverride",
}

META_TYPO_MAP = {
    "exludeFromExport": "excludeFromExport",
    "nameOveride": "nameOverride",
    "urlOveride": "urlOverride",
}


def _check_regex(pattern: str, field_name: str, app_name: str) -> str | None:
    if not pattern:
        return None
    try:
        re.compile(pattern)
        return None
    except re.error as e:
        return f"{app_name}: invalid regex in '{field_name}': {e} (pattern: {pattern!r})"


def _check_request_header_shape(settings: dict[str, Any], app_name: str) -> list[str]:
    if "requestHeader" not in settings:
        return []

    raw = settings["requestHeader"]
    if not isinstance(raw, list):
        return [
            f"{app_name}: 'requestHeader' must be a list of objects, "
            f"got {type(raw).__name__}"
        ]

    errors = []
    for i, entry in enumerate(raw):
        if not isinstance(entry, dict) or not isinstance(entry.get("requestHeader"), str):
            errors.append(
                f'{app_name}: requestHeader[{i}] must be an object like '
                f'{{"requestHeader": "Key: Value"}}'
            )
    return errors


def _well_formed_headers(settings: dict[str, Any]) -> list[str]:
    raw = settings.get("requestHeader")
    if not isinstance(raw, list):
        return []
    return [
        entry["requestHeader"]
        for entry in raw
        if isinstance(entry, dict) and isinstance(entry.get("requestHeader"), str)
    ]


def _find_spoofed_user_agent(settings: dict[str, Any]) -> str | None:
    """The browser marker of the first User-Agent header that spoofs a browser."""
    for header in _well_formed_headers(settings):
        lowered = header.lower()
        if not lowered.startswith("user-agent:"):
            continue
        marker = next((m for m in BROWSER_USER_AGENT_MARKERS if m.lower() in lowered), None)
        if marker:
            return marker
    return None


def _check_browser_user_agent(settings: dict[str, Any], app_name: str) -> list[str]:
    marker = _find_spoofed_user_agent(settings)
    if not marker:
        return []
    return [
        f"{app_name}: requestHeader User-Agent spoofs a browser "
        f"(contains {marker!r}); use {USER_AGENT!r} instead"
    ]


def _check_schema_default_user_agent() -> list[str]:
    marker = _find_spoofed_user_agent({"requestHeader": SETTINGS_SCHEMA["requestHeader"].default})
    if not marker:
        return []
    return [
        f"constants.py USER_AGENT spoofs a browser (contains {marker!r}); "
        f"it must identify as Obtainium, never as a browser"
    ]


def _valid_keys_for_source(source: str | None) -> set[str]:
    valid = set(COMMON_SETTINGS_KEYS) | set(DEPRECATED_SETTINGS_KEYS)
    if source and source in SOURCE_SPECIFIC_KEYS:
        valid |= SOURCE_SPECIFIC_KEYS[source]
    return valid


def _validate_known_fields(app: dict, app_name: str) -> list[str]:
    return [
        f"{app_name}: unknown field '{key}' (only {', '.join(APP_KEY_ORDER)} belong in an app file; "
        "drop Obtainium export state such as installedVersion or apkUrls)"
        for key in app
        if key not in APP_KEY_ORDER
    ]


def _validate_required_fields(app: dict, app_name: str) -> list[str]:
    return [
        f"{app_name}: missing required field '{f}'"
        for f in REQUIRED_FIELDS
        if f not in app
    ]


def _validate_url(app: dict, app_name: str) -> list[str]:
    errors = []
    url = app.get("url", "")
    if not url:
        return errors
    try:
        parsed = urlparse(url)
        if not parsed.scheme:
            errors.append(f"{app_name}: URL missing scheme (http/https): {url}")
        elif parsed.scheme not in ("http", "https"):
            errors.append(f"{app_name}: URL has non-http scheme: {parsed.scheme}")
        if not parsed.netloc:
            errors.append(f"{app_name}: URL missing host: {url}")
    except Exception as e:
        errors.append(f"{app_name}: malformed URL: {e}")
    return errors


def _validate_override_source(
    app: dict, app_name: str
) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    source = app.get("overrideSource")
    url = app.get("url", "")

    if source is not None and source not in VALID_SOURCES:
        errors.append(
            f"{app_name}: unknown overrideSource '{source}' "
            f"(valid: {', '.join(sorted(VALID_SOURCES))})"
        )
    elif source is None:
        warnings.append(f"{app_name}: missing overrideSource (auto-detection may be fragile)")

    if url and source:
        detected = detect_source_from_url(url)
        if detected and detected != source and source != "HTML" and detected != "HTML":
            warnings.append(
                f"{app_name}: URL host suggests '{detected}' but "
                f"overrideSource is '{source}'"
            )

    return errors, warnings


def _validate_apk_index(app: dict, app_name: str) -> list[str]:
    index = app.get("preferredApkIndex")
    if index is not None and (not isinstance(index, int) or index < 0):
        return [
            f"{app_name}: preferredApkIndex must be a non-negative integer, got {index!r}"
        ]
    return []


def _validate_meta(app: dict, app_name: str) -> list[str]:
    errors = []
    meta = app.get("meta", {})

    for key in meta:
        if key not in VALID_META_KEYS:
            errors.append(f"{app_name}: unknown meta key '{key}' (typo?)")

    for typo, correct in META_TYPO_MAP.items():
        if typo in meta:
            errors.append(f"{app_name}: typo in meta key '{typo}', should be '{correct}'")

    return errors


def _validate_categories(app: dict, app_name: str) -> list[str]:
    categories = app.get("categories")
    if not isinstance(categories, list) or not categories:
        return [f"{app_name}: 'categories' must be a non-empty list"]
    return [
        f"{app_name}: unknown category {category!r} (valid: {', '.join(CATEGORIES)})"
        for category in categories
        if category not in CATEGORIES
    ]


def check_category_colors(settings: dict[str, Any]) -> list[str]:
    """Obtainium creates a category it has no color for, so settings.json must cover exactly CATEGORIES."""
    try:
        colors = json.loads(settings.get("categories", "{}"))
    except (json.JSONDecodeError, TypeError) as e:
        return [f"settings.json: 'categories' is not a JSON object string: {e}"]
    errors = [f"settings.json: no color for category {name!r}" for name in CATEGORIES if name not in colors]
    errors += [f"settings.json: color for unknown category {name!r}" for name in colors if name not in CATEGORIES]
    return errors


def _validate_additional_settings(
    app: dict, app_name: str
) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    raw = app.get("additionalSettings")
    if raw is None:
        return errors, warnings

    try:
        settings = get_additional_settings(app)
    except (json.JSONDecodeError, TypeError) as e:
        errors.append(f"{app_name}: 'additionalSettings' is invalid: {e}")
        return errors, warnings

    if not isinstance(settings, dict):
        return errors, warnings

    for key in REGEX_SETTINGS_KEYS:
        value = settings.get(key, "")
        if isinstance(value, str):
            err = _check_regex(value, key, app_name)
            if err:
                errors.append(err)

    for i, link in enumerate(settings.get("intermediateLink", [])):
        if isinstance(link, dict):
            regex_val = link.get("customLinkFilterRegex", "")
            if isinstance(regex_val, str):
                err = _check_regex(regex_val, f"intermediateLink[{i}].customLinkFilterRegex", app_name)
                if err:
                    errors.append(err)

    errors += _check_request_header_shape(settings, app_name)
    errors += _check_browser_user_agent(settings, app_name)

    for key, replacement in DEPRECATED_SETTINGS_KEYS.items():
        if key in settings:
            warnings.append(
                f"{app_name}: deprecated key '{key}', use '{replacement}' instead"
            )

    source = effective_source(app)
    if source:
        valid_keys = _valid_keys_for_source(source)
        for key in settings:
            if key not in valid_keys:
                belongs_to = [
                    s for s, keys in SOURCE_SPECIFIC_KEYS.items()
                    if key in keys and s != source
                ]
                if belongs_to:
                    warnings.append(
                        f"{app_name}: additionalSettings key '{key}' "
                        f"is for {'/'.join(belongs_to)}, not {source}"
                    )

    return errors, warnings


def validate_app(app: dict[str, Any], file_name: str) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    app_name = app.get("name", file_name)

    errors += _validate_required_fields(app, app_name)
    errors += _validate_known_fields(app, app_name)
    errors += _validate_url(app, app_name)

    src_errors, src_warnings = _validate_override_source(app, app_name)
    errors += src_errors
    warnings += src_warnings

    errors += _validate_apk_index(app, app_name)
    errors += _validate_meta(app, app_name)
    errors += _validate_categories(app, app_name)

    settings_errors, settings_warnings = _validate_additional_settings(app, app_name)
    errors += settings_errors
    warnings += settings_warnings

    return errors, warnings


def check_duplicate_ids(apps: list[dict[str, Any]]) -> list[str]:
    errors = []
    ids_seen: dict[str, str] = {}

    for app in apps:
        if not should_include_app(app):
            continue

        app_id = app.get("id", "")
        app_name = app.get("name", "unknown")
        if not app_id:
            continue

        if app_id in ids_seen:
            errors.append(
                f"Duplicate ID '{app_id}': '{ids_seen[app_id]}' and '{app_name}'"
            )
        else:
            ids_seen[app_id] = app_name

    return errors


def check_file_names(app_files: list[tuple[Path, dict[str, Any]]]) -> list[str]:
    errors = []
    paths_by_slug: dict[str, list[Path]] = {}
    for path, app in app_files:
        slug = app_slug(app)
        if not slug:
            errors.append(f"{path.name}: display name has no ASCII letters or digits for a file name; set meta.nameOverride")
            continue
        paths_by_slug.setdefault(slug, []).append(path)
        expected = app_path(app, path.parent).name
        if path.name != expected:
            errors.append(f"{path.name}: should be named {expected} after its display name (run 'just normalize')")

    for slug, paths in paths_by_slug.items():
        if len(paths) > 1:
            names = ", ".join(path.name for path in paths)
            errors.append(f"{names}: display names collide on file name '{slug}.json'; give one a meta.nameOverride")
    return errors


def _print_errors(errors: list[str]) -> None:
    print(f"Validation failed with {len(errors)} error(s):\n")
    for error in errors:
        print(f"  x {error}")


def validate_json() -> int:
    schema_errors = _check_schema_default_user_agent()
    if schema_errors:
        _print_errors(schema_errors)
        return 1

    try:
        app_files = load_app_files()
        settings = load_pack_settings()
    except PackError as e:
        _print_errors([str(e)])
        return 1

    apps = [app for _, app in app_files]
    all_errors, all_warnings = [], []

    for path, app in app_files:
        errors, warnings = validate_app(app, path.name)
        all_errors.extend(errors)
        all_warnings.extend(warnings)

    all_errors.extend(check_file_names(app_files))
    all_errors.extend(check_category_colors(settings))
    all_errors.extend(check_duplicate_ids(apps))

    if all_warnings:
        print(f"Warnings ({len(all_warnings)}):\n")
        for warning in all_warnings:
            print(f"  ~ {warning}")
        print()

    if all_errors:
        _print_errors(all_errors)
        return 1

    print(f"Validation passed: {len(apps)} apps checked", end="")
    if all_warnings:
        print(f" ({len(all_warnings)} warnings)")
    else:
        print()
    return 0


if __name__ == "__main__":
    sys.exit(validate_json())
