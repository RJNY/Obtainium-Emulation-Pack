#!/usr/bin/env python3
"""Interactive CLI to add a new app file to src/apps/."""

import json
import sys
from pathlib import Path

from constants import CATEGORIES, PICKS_CATEGORY
from http_client import fetch_json, github_headers
from pack import PackError, app_path, load_app_files, load_apps, normalize_app, repo_relative, write_app
from package_id import format_detection_message, resolve_package_id
from utils import detect_source_from_url, get_display_name, load_dotenv, parse_owner_repo, should_include_app

REPO_SOURCES = {"GitHub", "GitLab", "Codeberg"}
REPO_API_URLS = {
    "GitHub": "https://api.github.com/repos",
    "Codeberg": "https://codeberg.org/api/v1/repos",
}


def _guess_author_and_name(url: str, source: str) -> tuple[str, str]:
    if source not in REPO_SOURCES:
        return "", ""
    try:
        owner, repo, _ = parse_owner_repo(url)
    except ValueError:
        return "", ""
    return owner, repo.replace("-", " ").replace("_", " ").title().strip()


def _repo_description(url: str, source: str) -> str:
    """The repo's own one-line description, or "" when it has none or can't be read."""
    if source not in REPO_API_URLS:
        return ""
    headers = github_headers() if source == "GitHub" else None
    try:
        owner, repo, _ = parse_owner_repo(url)
        info = fetch_json(f"{REPO_API_URLS[source]}/{owner}/{repo}", headers=headers).json()
    except (OSError, ValueError):
        return ""
    return " ".join((info.get("description") or "").split())


def prompt(message: str, default: str = "") -> str:
    if default:
        result = input(f"{message} [{default}]: ").strip()
        return result if result else default
    return input(f"{message}: ").strip()


def prompt_yes_no(message: str, default: bool = True) -> bool:
    default_str = "Y/n" if default else "y/N"
    result = input(f"{message} [{default_str}]: ").strip().lower()
    if not result:
        return default
    return result in ("y", "yes")


def select_menu(title: str, choices: list[str], default: int = 0) -> str:
    if not sys.stdin.isatty():
        return _select_menu_fallback(title, choices, default)

    try:
        return _select_menu_curses(title, choices, default)
    except Exception:
        return _select_menu_fallback(title, choices, default)


def _select_menu_curses(title: str, choices: list[str], default: int = 0) -> str:
    import curses

    def menu(stdscr: "curses.window") -> str:
        curses.curs_set(0)
        current = default

        while True:
            stdscr.clear()
            stdscr.addstr(0, 0, title)
            stdscr.addstr(1, 0, "(Use arrow keys, Enter to select)")

            for i, choice in enumerate(choices):
                y = i + 3
                if i == current:
                    stdscr.attron(curses.A_REVERSE)
                    stdscr.addstr(y, 2, f" {choice} ")
                    stdscr.attroff(curses.A_REVERSE)
                else:
                    stdscr.addstr(y, 2, f" {choice} ")

            stdscr.refresh()
            key = stdscr.getch()

            if key == curses.KEY_UP and current > 0:
                current -= 1
            elif key == curses.KEY_DOWN and current < len(choices) - 1:
                current += 1
            elif key in (curses.KEY_ENTER, 10, 13):
                return choices[current]
            elif key == 27:
                return choices[default]

    return curses.wrapper(menu)


def _select_menu_fallback(title: str, choices: list[str], default: int = 0) -> str:
    print(f"\n{title}")
    for i, choice in enumerate(choices):
        marker = ">" if i == default else " "
        print(f"  {marker} {i + 1}. {choice}")

    while True:
        result = input(f"Enter number [{default + 1}]: ").strip()
        if not result:
            return choices[default]
        try:
            idx = int(result) - 1
            if 0 <= idx < len(choices):
                return choices[idx]
        except ValueError:
            pass
        print("Invalid choice, try again.")


def _prompt_name_override(name: str) -> str | None:
    """Ask until the display name maps to a free file name in src/apps/."""
    print("")
    override = input("App name override - leave blank to skip (sets display name in both Obtainium & README): ").strip()
    while True:
        app_file = app_path({"name": name, "meta": {"nameOverride": override}})
        if app_file.stem and not app_file.exists():
            if override:
                print("  Will set additionalSettings.appName and meta.nameOverride")
            print(f"  File: {repo_relative(app_file)}")
            return override or None
        problem = (
            f"{app_file.name} is taken by another app"
            if app_file.stem
            else "The name has no letters or digits for a file name"
        )
        print(f"  {problem}. Pick a distinct name override.")
        override = input("App name override: ").strip()


def _names_using_id(apps: list[dict], app_id: str) -> list[str]:
    return [get_display_name(app) for app in apps if app.get("id") == app_id]


def _prompt_package_id(url: str, source: str, existing_apps: list[dict]) -> str | None:
    print("\nLooking up Android package ID...")
    detection = resolve_package_id(url, source)
    print(f"  {format_detection_message(detection)}")
    if detection.package_id is None and detection.errors:
        for err in detection.errors[1:3]:
            print(f"  note: {err}")

    app_id = prompt("Android package ID (e.g., com.example.app)", detection.package_id or "")
    if not app_id:
        print("Package ID is required.")
        return None

    same_id = _names_using_id(existing_apps, app_id)
    if same_id:
        print(f"  Warning: '{app_id}' is already used by {', '.join(same_id)}.")
        print("  Obtainium can't import two apps with one ID, so only one of them may ship in the pack.")
        if not prompt_yes_no("  Continue anyway?", False):
            return None
    return app_id


def _shipped_app_files_using_id(app_id: str) -> list[tuple[Path, dict]]:
    return [(path, app) for path, app in load_app_files() if app.get("id") == app_id and should_include_app(app)]


def _prompt_exclude_from_export(clashing_apps: list[dict]) -> bool:
    if not clashing_apps:
        return False
    names = ", ".join(get_display_name(app) for app in clashing_apps)
    print(f"\n{names} already ships with this package ID. The stable app should ship; the other is install-link only.")
    return prompt_yes_no(f"Exclude this app from export so {names} keeps shipping?", True)


def _exclude_from_export(app_files: list[tuple[Path, dict]]) -> None:
    for path, app in app_files:
        app.setdefault("meta", {})["excludeFromExport"] = True
        write_app(app, path)
        print(f"  {get_display_name(app)} is now install-link only ({repo_relative(path)})")


def _prompt_description(url: str, source: str) -> str:
    print("\nDescribe the app in a few words to a sentence (shown in both Obtainium & README).")
    suggestion = _repo_description(url, source)
    if suggestion:
        print("  Found the repo's own description. Press Enter to use it, or type a shorter one.")
    return prompt("Description", suggestion)


def _prompt_category() -> str:
    contributor_categories = [category for category in CATEGORIES if category != PICKS_CATEGORY]
    category = select_menu("Select category:", contributor_categories)
    print(f"  Selected: {category}")
    return category


def generate_app_entry(
    app_id: str,
    url: str,
    author: str,
    name: str,
    categories: list[str],
    source: str,
    readme_only: bool = False,
    include_prereleases: bool = False,
    verify_latest_tag: bool = False,
    allow_id_change: bool = False,
    app_name_override: str | None = None,
    url_override: str | None = None,
    description: str = "",
) -> dict:
    settings: dict[str, object] = {}
    if "Track Only" in categories:
        settings["trackOnly"] = True
    if include_prereleases:
        settings["includePrereleases"] = True
    if verify_latest_tag:
        settings["verifyLatestTag"] = True
    if app_name_override:
        settings["appName"] = app_name_override
    if description:
        settings["about"] = description

    app = {
        "id": app_id,
        "url": url,
        "author": author,
        "name": name,
        "preferredApkIndex": 0,
        "additionalSettings": settings,
        "categories": categories,
        "allowIdChange": allow_id_change,
        "overrideSource": source,
    }

    meta = {}
    if readme_only:
        meta["excludeFromExport"] = True

    if app_name_override:
        meta["nameOverride"] = app_name_override
    if url_override:
        meta["urlOverride"] = url_override

    if meta:
        app["meta"] = meta

    return normalize_app(app)


def main() -> int:
    try:
        existing_apps = load_apps()
    except PackError as e:
        print(f"Error: {e}")
        return 1

    print("=" * 50)
    print("  Add New App to Obtainium Emulation Pack")
    print("=" * 50)

    url = prompt("\nApp URL (GitHub/GitLab/etc.)")
    if not url:
        print("URL is required.")
        return 1

    source = detect_source_from_url(url)
    if source:
        print(f"  Detected source: {source}")
    else:
        source = prompt("Source type", "GitHub")

    author, name = _guess_author_and_name(url, source)
    if author:
        print(f"  Detected author: {author}")
        print(f"  Detected name: {name}")

    author = prompt("Author", author)
    name = prompt("App name", name)
    app_name_override = _prompt_name_override(name)

    load_dotenv()
    app_id = _prompt_package_id(url, source, existing_apps)
    if not app_id:
        print("Cancelled.")
        return 1

    description = _prompt_description(url, source)
    category = _prompt_category()

    clashing_files = _shipped_app_files_using_id(app_id)
    readme_only = _prompt_exclude_from_export([app for _, app in clashing_files])
    print(f"  Ships in the pack: {'No, install link only' if readme_only else 'Yes'}")

    include_prereleases = prompt_yes_no("Include pre-releases?", False)
    print(f"  Include pre-releases: {'Yes' if include_prereleases else 'No'}")

    verify_latest_tag = prompt_yes_no("Verify latest tag?", False)
    print(f"  Verify latest tag: {'Yes' if verify_latest_tag else 'No'}")

    allow_id_change = prompt_yes_no("Allow ID change?", False)
    print(f"  Allow ID change: {'Yes' if allow_id_change else 'No'}")

    url_override = input("Homepage URL override - leave blank to skip: ").strip()

    app_entry = generate_app_entry(
        app_id=app_id,
        url=url,
        author=author,
        name=name,
        categories=[category],
        source=source,
        readme_only=readme_only,
        include_prereleases=include_prereleases,
        verify_latest_tag=verify_latest_tag,
        allow_id_change=allow_id_change,
        app_name_override=app_name_override,
        url_override=url_override or None,
        description=description,
    )

    print("\n" + "=" * 50)
    print("  Generated Entry Preview")
    print("=" * 50)
    print(json.dumps(app_entry, indent=2))

    app_file = app_path(app_entry)
    if not prompt_yes_no(f"\nSave this app as {repo_relative(app_file)}?", True):
        print("Cancelled.")
        return 0

    write_app(app_entry, app_file)
    print(f"\nApp saved to {repo_relative(app_file)}")
    if not readme_only:
        _exclude_from_export(clashing_files)

    if prompt_yes_no("\nRun live test on this app?", True):
        from importlib import import_module

        test_mod = import_module("test-apps")
        print()
        result = test_mod.test_app(app_entry)
        test_mod.print_result(result, verbose=True)
        if not result.passed:
            print("\nThe app config failed the live test.")
            print("The entry has been saved - you may want to fix the config and re-test.")
        print()

    print("Next steps:")
    print("  1. Run 'just validate' to catch duplicate IDs and config errors")
    print("  2. Optional: run 'just generate readme' and check the app's row in out/README.md")
    print(f"  3. Commit {repo_relative(app_file)}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
