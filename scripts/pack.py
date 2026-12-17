"""Read and write the pack source: one JSON file per app in src/apps/, plus src/settings.json."""

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from constants import APPS_DIR, LEGACY_APPS_FILE, REPO_ROOT, SETTINGS_FILE, SETTINGS_SCHEMA
from utils import get_display_name, order_app_keys, order_keys, strip_app_field_defaults

SETTINGS_KEY_ORDER = list(SETTINGS_SCHEMA)


class PackError(Exception):
    pass


def repo_relative(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix() if path.is_relative_to(REPO_ROOT) else str(path)


def app_slug(app: dict[str, Any]) -> str:
    """Filename stem for an app: its display name, ASCII-folded and kebab-cased."""
    ascii_name = unicodedata.normalize("NFKD", get_display_name(app)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def app_path(app: dict[str, Any], apps_dir: Path = APPS_DIR) -> Path:
    return apps_dir / f"{app_slug(app)}.json"


def normalize_app(app: dict[str, Any]) -> dict[str, Any]:
    """Drop default top-level fields and put app and settings keys in canonical order."""
    app = strip_app_field_defaults(app)
    settings = app.get("additionalSettings")
    if isinstance(settings, dict):
        app["additionalSettings"] = order_keys(settings, SETTINGS_KEY_ORDER)
    return order_app_keys(app)


def dump_json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise PackError(f"{repo_relative(path)}: invalid JSON: {e}") from e


def load_app_files(apps_dir: Path = APPS_DIR) -> list[tuple[Path, dict[str, Any]]]:
    if LEGACY_APPS_FILE.exists():
        raise PackError(
            f"{repo_relative(LEGACY_APPS_FILE)} was replaced by one file per app in {repo_relative(APPS_DIR)}/. "
            "Move its apps there."
        )
    if not apps_dir.is_dir():
        raise PackError(f"{repo_relative(apps_dir)} not found")
    app_files = []
    for path in sorted(apps_dir.glob("*.json")):
        app = read_json(path)
        if not isinstance(app, dict):
            raise PackError(f"{repo_relative(path)}: expected one app object")
        app_files.append((path, app))
    return app_files


def load_apps(apps_dir: Path = APPS_DIR) -> list[dict[str, Any]]:
    return [app for _, app in load_app_files(apps_dir)]


def load_pack_settings() -> dict[str, Any]:
    return read_json(SETTINGS_FILE)


def write_app(app: dict[str, Any], path: Path) -> None:
    path.write_text(dump_json(normalize_app(app)), encoding="utf-8")
