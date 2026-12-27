"""Shared utility functions for Obtainium Emulation Pack scripts."""

import copy
import json
import os
import urllib.parse
from typing import Any
from urllib.parse import urlparse

from constants import (
    APP_FIELD_DEFAULTS,
    APP_KEY_ORDER,
    LINK_OMITTABLE_SETTINGS,
    LINK_OMITTABLE_VALUES,
    OBTAINIUM_LINK_FIELDS,
    OBTAINIUM_SCHEME,
    REDIRECT_URL,
    REPO_ROOT,
    SETTINGS_SCHEMA,
    SOURCE_HOST_MAP,
)


def load_dotenv() -> None:
    """Load .env into os.environ. Real env vars take precedence. Blank values skipped."""
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return

    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip().strip("\"'")
            if key and value and key not in os.environ:
                os.environ[key] = value


def detect_source_from_url(url: str) -> str | None:
    """Match a URL's host against SOURCE_HOST_MAP, including subdomains."""
    try:
        host = urlparse(url).netloc.lower().removeprefix("www.")
    except ValueError:
        return None
    for domain, source in SOURCE_HOST_MAP.items():
        if host == domain or host.endswith(f".{domain}"):
            return source
    return None


def effective_source(app: dict[str, Any]) -> str | None:
    return app.get("overrideSource") or detect_source_from_url(app.get("url", ""))


def parse_owner_repo(url: str) -> tuple[str, str, str]:
    """(owner, repo, host) from a forge repo URL such as https://github.com/owner/repo."""
    parsed = urlparse(url)
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        raise ValueError(f"Cannot parse owner/repo from: {url}")
    return parts[0], parts[1], parsed.netloc.lower()


def should_include_app(app: dict[str, Any]) -> bool:
    return not app.get("meta", {}).get("excludeFromExport", False)


def in_pack_marker(app: dict[str, Any]) -> str:
    return "✅" if should_include_app(app) else "-"


def get_display_name(app: dict[str, Any]) -> str:
    return app.get("meta", {}).get("nameOverride") or app.get("name", "")


def get_application_url(app: dict[str, Any]) -> str:
    return app.get("meta", {}).get("urlOverride") or app.get("url", "")


def order_keys(d: dict[str, Any], key_order: list[str]) -> dict[str, Any]:
    """Copy of d with keys in key_order first, then any others in their original order."""
    ordered = {key: d[key] for key in key_order if key in d}
    ordered.update({key: value for key, value in d.items() if key not in ordered})
    return ordered


def order_app_keys(app: dict[str, Any]) -> dict[str, Any]:
    return order_keys(app, APP_KEY_ORDER)


def hydrate_app_fields(app: dict[str, Any]) -> dict[str, Any]:
    """Copy of app with omitted top-level defaults restored, in canonical key order."""
    return order_app_keys({**APP_FIELD_DEFAULTS, **app})


def is_app_field_default(key: str, value: Any) -> bool:
    if key not in APP_FIELD_DEFAULTS:
        return False
    default = APP_FIELD_DEFAULTS[key]
    return type(value) is type(default) and value == default


def strip_app_field_defaults(app: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in app.items() if not is_app_field_default(key, value)}


def get_additional_settings(app: dict[str, Any]) -> dict[str, Any]:
    """Return additionalSettings as a dict, whether stored as object or JSON string."""
    raw = app.get("additionalSettings", {})
    if isinstance(raw, str):
        return json.loads(raw) if raw else {}
    if isinstance(raw, dict):
        return raw
    return {}


def get_defaults_for_source(source: str | None) -> dict[str, Any]:
    """Return the full default settings dict for a given source type."""
    defaults: dict[str, Any] = {}
    for key, defn in SETTINGS_SCHEMA.items():
        if source is None or source in defn.sources:
            defaults[key] = copy.deepcopy(defn.default)
    return defaults


def hydrate_settings(sparse: dict[str, Any], source: str | None) -> dict[str, Any]:
    """Merge sparse settings with schema defaults to produce a full settings dict.

    Keys are ordered according to SETTINGS_SCHEMA insertion order.
    """
    defaults = get_defaults_for_source(source)
    defaults.update(sparse)
    return defaults


def stringify_additional_settings(
    settings: dict[str, Any],
    source: str | None = None,
) -> str:
    """Hydrate and stringify settings for Obtainium consumption."""
    hydrated = hydrate_settings(settings, source)
    return json.dumps(hydrated, separators=(",", ":"))


def export_app(app: dict[str, Any]) -> dict[str, Any]:
    """The app as Obtainium imports it: defaults restored, meta dropped, settings hydrated and stringified."""
    exported = hydrate_app_fields(app)
    exported.pop("meta", None)
    settings = get_additional_settings(exported)
    exported["additionalSettings"] = stringify_additional_settings(settings, exported.get("overrideSource"))
    return exported


def _is_omittable_setting(key: str, value: Any) -> bool:
    return key in LINK_OMITTABLE_SETTINGS and any(
        value == omittable and type(value) is type(omittable) for omittable in LINK_OMITTABLE_VALUES
    )


def _link_settings(settings_json: str) -> str:
    settings = json.loads(settings_json)
    kept = {key: value for key, value in settings.items() if not _is_omittable_setting(key, value)}
    return json.dumps(kept, separators=(",", ":"))


def make_obtainium_link(app: dict[str, Any]) -> str:
    """Deep link with null fields and Obtainium-filled defaults omitted to keep the README small."""
    exported = export_app(app)
    exported["additionalSettings"] = _link_settings(exported["additionalSettings"])
    payload = {key: exported[key] for key in OBTAINIUM_LINK_FIELDS if exported.get(key) is not None}
    encoded = urllib.parse.quote(json.dumps(payload, separators=(",", ":")), safe="")
    return f"{REDIRECT_URL}?r={OBTAINIUM_SCHEME}{encoded}"
