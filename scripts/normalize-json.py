#!/usr/bin/env python3
"""Order keys, drop default-valued top-level fields and name each file in src/apps/ after its app."""

import sys
from pathlib import Path
from typing import Any

from pack import PackError, app_path, dump_json, load_app_files, normalize_app


def _rewrite(path: Path, app: dict[str, Any]) -> bool:
    text = dump_json(normalize_app(app))
    if path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8")
    print(f"Normalized {path.name}")
    return True


def _rename(path: Path, app: dict[str, Any]) -> bool:
    target = app_path(app, path.parent)
    if target.name == path.name:
        return False
    if target.exists() and not target.samefile(path):
        raise PackError(f"Cannot rename {path.name} to {target.name}: {target.name} already exists")
    path.rename(target)
    print(f"Renamed {path.name} to {target.name}")
    return True


def normalize() -> int:
    try:
        app_files = load_app_files()
        changes = 0
        for path, app in app_files:
            changes += _rewrite(path, app)
            changes += _rename(path, app)
    except PackError as e:
        print(f"Error: {e}")
        return 1

    if not changes:
        print(f"All {len(app_files)} apps already normalized")
    return 0


if __name__ == "__main__":
    sys.exit(normalize())
