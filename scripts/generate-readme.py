"""Build the README from pages/*.md and an app table generated from src/apps/."""

import argparse
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from constants import PICKS_CATEGORY, REPO_ROOT
from help_formatter import StyledHelpFormatter
from pack import PackError, app_slug, load_apps, repo_relative
from utils import get_additional_settings, get_application_url, get_display_name, make_obtainium_link

PAGES_DIR = REPO_ROOT / "pages"
DEFAULT_OUTPUT = REPO_ROOT / "out" / "README.md"
IMAGE_FILES = {"get": "obtainium.svg", "star": "star.svg"}
ICON = "![Add to Obtainium][get]"
# GitHub links every image to its own file unless it sits in a <picture>.
STAR = "<picture>![RJNY's Essentials][star]</picture>"
# GitHub shrinks table images to their column's text width; invisible figure spaces hold the star column open.
STAR_COLUMN_HEADER = "&#8199;" * 3

TABLE_INTRO = [
    "## What's in the Pack\n",
    f"{ICON} = Add to Obtainium\n",
    f"{STAR} = RJNY's Essentials: The apps every device should have.\n",
]
TABLE_HEADER = [
    f"| {STAR_COLUMN_HEADER} | Get | App | Description |",
    "|:--:|:---:|-----|-------------|",
]

MISSING_DESCRIPTION = "_No description yet_"


def _group_apps_by_category(apps: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for app in apps:
        for category in app.get("categories", []):
            if category != PICKS_CATEGORY:
                grouped[category].append(app)
    return {category: grouped[category] for category in sorted(grouped)}


def _description(app: dict[str, Any]) -> str:
    """The app's "about" text, made safe for a single Markdown table cell."""
    about = get_additional_settings(app).get("about", "")
    return " ".join(about.split()).replace("|", "\\|") or MISSING_DESCRIPTION


def _table_row(app: dict[str, Any]) -> str:
    star = STAR if PICKS_CATEGORY in app.get("categories", []) else ""
    name = f"[{get_display_name(app)}]({get_application_url(app)})"
    install = f"[{ICON}][{app_slug(app)}]"
    return f"| {star} | {install} | {name} | {_description(app)} |"


def _link_definitions(apps: list[dict[str, Any]], pages_url: str) -> list[str]:
    definitions = [f"[{ref}]: {pages_url}/{file}" for ref, file in IMAGE_FILES.items()]
    definitions.extend(f"[{app_slug(app)}]: {make_obtainium_link(app)}" for app in apps)
    return definitions


def generate_category_tables(apps: list[dict[str, Any]], pages_url: str) -> str:
    lines = list(TABLE_INTRO)
    for category, category_apps in _group_apps_by_category(apps).items():
        lines.append(f"### {category}\n")
        lines.extend(TABLE_HEADER)
        lines.extend(_table_row(app) for app in sorted(category_apps, key=lambda app: get_display_name(app).lower()))
        lines.append("")
    lines.extend(_link_definitions(apps, pages_url))
    return "\n".join(lines)


def _read_page(name: str) -> str:
    return (PAGES_DIR / name).read_text(encoding="utf-8")


def _pages_url_for(output: Path) -> str:
    return Path(os.path.relpath(PAGES_DIR, output.parent)).as_posix()


def build_readme(apps: list[dict[str, Any]], output: Path) -> str:
    sections = [
        _read_page("header.md"),
        generate_category_tables(apps, _pages_url_for(output)),
        _read_page("faq.md"),
        _read_page("footer.md"),
    ]
    return "\n\n".join(section.strip() for section in sections) + "\n"


def main(output: Path) -> int:
    try:
        readme = build_readme(load_apps(), output)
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
