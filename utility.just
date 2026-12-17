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
