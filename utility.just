DIM := "\u{1B}[2m"

[private]
_generate-help:
    @echo '{{YELLOW}}usage:{{NORMAL}} just generate [subcommand]'
    @echo ''
    @echo 'Generate release artifacts and documentation from src/apps/.'
    @echo ''
    @echo '{{BOLD}}subcommands:{{NORMAL}}'
    @echo '  {{GREEN}}just generate{{NORMAL}}              {{DIM}}Generate all output files{{NORMAL}}'
    @echo '  {{GREEN}}just generate help{{NORMAL}}         {{DIM}}Show this help{{NORMAL}}'
    @echo '  {{GREEN}}just generate readme{{NORMAL}}       {{DIM}}Preview the README in out/README.md{{NORMAL}}'
    @echo '  {{GREEN}}just generate json{{NORMAL}}         {{DIM}}Generate the release JSON{{NORMAL}}'

[private]
_generate-all: _generate-readme _generate-json

[private]
_generate-readme:
    @python scripts/generate-readme.py

[private]
_generate-json:
    @python scripts/minify-json.py

[private]
_ruff *args:
    #!/usr/bin/env sh
    pinned="$(grep '^ruff==' requirements-dev.txt)"
    if command -v uvx >/dev/null 2>&1; then
        exec uvx --from "$pinned" ruff {{ args }}
    fi
    if ! command -v ruff >/dev/null 2>&1; then
        echo "ruff not found. Install the pinned version with: pip install -r requirements-dev.txt"
        exit 1
    fi
    installed="ruff==$(ruff --version | cut -d' ' -f2)"
    if [ "$installed" != "$pinned" ]; then
        echo "Warning: you have $installed but CI uses $pinned. Results may differ. To match: pip install -r requirements-dev.txt"
    fi
    exec ruff {{ args }}
