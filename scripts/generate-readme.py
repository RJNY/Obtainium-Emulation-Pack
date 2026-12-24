"""Build the README from pages/*.md and an app table generated from src/apps/."""

import argparse
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from constants import REPO_ROOT
from help_formatter import StyledHelpFormatter
from pack import PackError, load_apps, repo_relative
from utils import (
    get_additional_settings,
    get_application_url,
    get_display_name,
    in_pack_marker,
    make_obtainium_link,
)

PAGES_DIR = REPO_ROOT / "pages"
DEFAULT_OUTPUT = REPO_ROOT / "out" / "README.md"

TABLE_INTRO = [
    "## What's in the Pack\n",
    "Don't want the whole pack? Browse the tables below on your device "
    "and tap the **Add to Obtainium!** links for just the apps you want.\n",
]
TABLE_HEADER = [
    "| App | Description | Add to Obtainium | In pack |",
    "|-----|-------------|------------------|:-------:|",
]

MISSING_DESCRIPTION = "_No description yet_"


def _group_apps_by_category(apps: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for app in apps:
        for category in app.get("categories", []):
            grouped[category].append(app)
    return {category: grouped[category] for category in sorted(grouped)}


def _description(app: dict[str, Any]) -> str:
    """The app's "about" text, made safe for a single Markdown table cell."""
    about = get_additional_settings(app).get("about", "")
    return " ".join(about.split()).replace("|", "\\|") or MISSING_DESCRIPTION


def _table_row(app: dict[str, Any]) -> str:
    name = f'<a href="{get_application_url(app)}">{get_display_name(app)}</a>'
    install = f'<a href="{make_obtainium_link(app)}">Add to Obtainium!</a>'
    return f"| {name} | {_description(app)} | {install} | {in_pack_marker(app)} |"


def generate_category_tables(apps: list[dict[str, Any]]) -> str:
    lines = list(TABLE_INTRO)
    for category, category_apps in _group_apps_by_category(apps).items():
        lines.append(f"### {category}\n")
        lines.extend(TABLE_HEADER)
        lines.extend(_table_row(app) for app in sorted(category_apps, key=lambda app: get_display_name(app).lower()))
        lines.append("")
    return "\n".join(lines)


def _read_page(name: str) -> str:
    return (PAGES_DIR / name).read_text(encoding="utf-8")


def build_readme(apps: list[dict[str, Any]]) -> str:
    sections = [
        _read_page("header.md"),
        generate_category_tables(apps),
        _read_page("faq.md"),
        _read_page("footer.md"),
    ]
    return "\n\n".join(section.strip() for section in sections) + "\n"


def main(output: Path) -> int:
    try:
        readme = build_readme(load_apps())
    except PackError as e:
        print(f"Error: {e}")
        return 1
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(readme, encoding="utf-8")
    print(f"README written to {repo_relative(output)}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Build the README. The committed README.md is written by CI only.",
        formatter_class=StyledHelpFormatter,
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output path (default: {repo_relative(DEFAULT_OUTPUT)})",
    )
    sys.exit(main(parser.parse_args().output))
