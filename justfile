import 'utility.just'

[private]
default:
    @echo '{{YELLOW}}Tip:{{NORMAL}} Recipes with {{BOLD}}*args{{NORMAL}} accept {{BOLD}}-h{{NORMAL}} for help.'
    @just --list

# Interactive CLI to add a new app
[group('CLI Tools')]
add-app:
    @python scripts/add-app.py

# Resolve Android package ID from a repo/release URL
[group('CLI Tools')]
package-id *args:
    @python scripts/package_id.py {{ args }}

# Validate, normalize, and generate all output files
[group('Release')]
build: unit validate normalize generate

# Tag a release; the release.yml workflow builds and publishes it
[group('Release')]
release *args:
    @python scripts/release.py {{ args }}

# Validate app files for errors (structure, regex syntax, source types)
[group('Formatting')]
validate:
    @python scripts/validate-json.py

# Order keys, drop default fields and name app files after their apps
[group('Formatting')]
normalize:
    @python scripts/normalize-json.py

# Check lint and formatting without changing files (ruff version pinned in requirements-dev.txt)
[group('Formatting')]
lint:
    #!/usr/bin/env sh
    status=0
    just _ruff check scripts tests || status=1
    just _ruff format --check scripts tests || status=1
    exit "$status"

# Rewrite scripts and tests in ruff's format
[group('Formatting')]
format:
    @just _ruff format scripts tests

# Run the offline unit tests for the scripts
[group('Formatting')]
unit:
    @python -m unittest discover -s tests -t .

# Live-test app configs
[group('Release')]
test *args:
    @python scripts/test-apps.py {{ args }}

# Dry-run the scheduled test workflow (no issues created)
test-cron *args:
    @{{ if args == "-h" { "python scripts/test-apps.py -h" } else if args == "--help" { "python scripts/test-apps.py -h" } else { "python scripts/test-apps.py --json " + args + " > /tmp/test-results.json && python scripts/process-test-results.py /tmp/test-results.json --dry-run --run-url local" } }}

# Type text into the focused input field on a connected Android device
[group('ADB')]
adb-type text:
    @adb shell input text '{{ text }}'

# Take a screenshot from the connected Android device and open it
[group('ADB')]
adb-screenshot:
    @adb exec-out screencap -p > /tmp/adb-screenshot.png && open /tmp/adb-screenshot.png

# Push a release JSON to the connected Android device's Downloads folder
[group('ADB')]
adb-push: _generate-json
    @adb push obtainium-emulation-pack-latest.json /sdcard/Download/obtainium-emulation-pack-latest.json

# Generate output files
generate *args:
    @{{ if args == "help" { "just _generate-help" } else if args == "-h" { "just _generate-help" } else if args == "--help" { "just _generate-help" } else if args == "readme" { "just _generate-readme" } else if args == "json" { "just _generate-json" } else if args == "" { "just _generate-all" } else { "echo 'Unknown generate subcommand: " + args + ". Run just generate help.' && exit 1" } }}
