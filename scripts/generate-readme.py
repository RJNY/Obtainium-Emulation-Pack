"""Stitch multiple markdown files into a single README."""

import argparse
import sys
from pathlib import Path

from help_formatter import StyledHelpFormatter

DEFAULT_OUTPUT = "out/README.md"


def stitch_markdown_files(markdown_files: list[str], output_file: str) -> None:
    combined_content = []

    for file in markdown_files:
        path = Path(file)
        if not path.exists():
            print(f"File not found: {file}")
            sys.exit(1)

        content = path.read_text(encoding="utf-8").strip()
        combined_content.append(content)

    output_path = Path(output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n\n".join(combined_content) + "\n", encoding="utf-8")

    print(f"{output_file} successfully created with {len(markdown_files)} sections.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Stitch markdown files into a README. The committed README.md is written by CI only.",
        formatter_class=StyledHelpFormatter,
    )
    parser.add_argument("files", nargs="+", help="Markdown files to stitch, in order")
    parser.add_argument(
        "--output", "-o",
        default=DEFAULT_OUTPUT,
        help=f"Output path (default: {DEFAULT_OUTPUT})",
    )
    args = parser.parse_args()
    stitch_markdown_files(args.files, args.output)
