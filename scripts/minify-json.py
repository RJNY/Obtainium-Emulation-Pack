"""Build the minified release JSON from src/apps/ and src/settings.json."""

import argparse
import json
import sys
from pathlib import Path

from constants import PACK_JSON
from help_formatter import StyledHelpFormatter
from pack import PackError, load_apps, load_pack_settings, repo_relative
from utils import export_app, should_include_app


def minify_json(output_file: Path) -> int:
    try:
        apps = [export_app(app) for app in load_apps() if should_include_app(app)]
        settings = load_pack_settings()
    except PackError as e:
        print(f"Error: {e}")
        return 1
    if not apps:
        print("Error: no apps to export")
        return 1

    pack = {"apps": apps, "settings": settings}
    output_file.write_text(json.dumps(pack, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"Minified JSON saved to {repo_relative(output_file)} ({len(apps)} apps included)")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Build the minified release JSON.",
        formatter_class=StyledHelpFormatter,
    )
    parser.add_argument(
        "output",
        nargs="?",
        type=Path,
        default=PACK_JSON,
        help=f"Output JSON file (default: {PACK_JSON.name})",
    )
    sys.exit(minify_json(parser.parse_args().output))
