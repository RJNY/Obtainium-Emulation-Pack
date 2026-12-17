# Contributing

## Prerequisites

- Python 3.11+
- [just](https://github.com/casey/just) (task runner)
- Git

## Quick Start

```bash
# Clone the repository
git clone https://github.com/RJNY/Obtainium-Emulation-Pack.git
cd Obtainium-Emulation-Pack

just add-app                    # interactive CLI to add a new app
just test --verbose --apks      # verify configs resolve to real APKs (with full details)
just build                      # test, validate, normalize, and generate all output files
```

## Project Structure

```
justfile                         # Primary task runner (run `just` to see commands)
utility.just                     # Private helper recipes (imported by justfile)
src/
  applications.json              # Source of truth - all app definitions
scripts/
  constants.py                   # Shared constants and Obtainium source schema
  utils.py                       # Shared utility functions and .env loader
  help_formatter.py              # Styled argparse help formatter (ANSI colors)
  validate-json.py               # Validates applications.json
  test-apps.py                   # Live-tests configs resolve to downloadable APKs
  add-app.py                     # Interactive CLI to add a new app
  generate-table.py              # Generates the README table
  generate-readme.py             # Stitches markdown files into README
  minify-json.py                 # Creates the release JSON
  normalize-json.py              # Sort by category and name, order keys and backfill defaults
  process-test-results.py        # Processes scheduled test results, manages GitHub issues
  release.py                     # Automated release workflow (tag, push, gh release)
pages/
  header.md                      # README header/intro
  table.md                       # Generated - app tables (do not edit)
  faq.md                         # FAQ section
  footer.md                      # Short section linking here (stitched into README)
obtainium-emulation-pack-latest.json           # Release JSON - built locally, not committed (gitignored)
```

## Adding a New Application

### Option A: Quick Add (Recommended for GitHub apps)

Use the interactive CLI to quickly add a new app:

```bash
just add-app
```

This will:

- Prompt you for the GitHub URL
- Auto-detect the source, author, and app name
- Auto-detect the Android package ID when possible (repo `applicationId` / `namespace`, then latest release APK manifest)
- Ask you to confirm or edit the package ID, then pick a category
- Generate proper Obtainium settings
- Add the app to `applications.json`

> **Tip:** `just add-app` tries to resolve the package ID for you. You can also run `python scripts/package_id.py <repo-url>` to print it alone. If detection fails, open the app in Obtainium - the package ID is displayed directly below the source URL (e.g., `com.example.android`).

After running, execute `just build` to regenerate all files.

### Option B: Manual Add (For complex configs or non-GitHub sources)

#### Step 1: Export the app config from Obtainium

1. Open Obtainium on your device
2. Add the app you want to include (configure it how you want)
3. Long-press the app and select "Export"
4. Choose "Obtainium Export" format
5. Transfer the JSON to your computer

#### Step 2: Add the app to applications.json

Open `src/applications.json` and add your app to the `apps` array:

```json
{
  "id": "com.example.emulator",
  "url": "https://github.com/example/emulator",
  "author": "example",
  "name": "Example Emulator",
  "preferredApkIndex": 0,
  "additionalSettings": {
    "apkFilterRegEx": "arm64",
    "about": "Example emulator description"
  },
  "categories": ["Emulator"],
  "overrideSource": "GitHub"
}
```

> **Note:** `additionalSettings` is a **sparse JSON object** - only include values that differ from the defaults. The full settings are hydrated automatically at export time. See `scripts/constants.py` for the schema and default values.

#### Step 3: Add meta fields (optional)

Add a `meta` object to customize how the app appears:

```json
{
  "id": "com.example.emulator",
  "url": "https://github.com/example/emulator",
  "author": "example",
  "name": "Example Emulator",
  "preferredApkIndex": 0,
  "additionalSettings": {
    "apkFilterRegEx": "arm64",
    "about": "Example emulator description"
  },
  "categories": ["Emulator"],
  "overrideSource": "GitHub",
  "meta": {
    "nameOverride": "Example Emu",
    "urlOverride": "https://example-emu.org"
  }
}
```

#### Step 4: Validate, test, and regenerate

```bash
just test AppName --verbose --apks  # verify your app config resolves to a real APK
just validate                       # check for structural errors
just build                          # test, validate, normalize, and generate all output files
```

### User-Agent policy

**Do not spoof a browser User-Agent.** Identify honestly. The project default is already set for HTML sources, so you do not need to add a `requestHeader` at all. Validation may fail if a browser User-Agent is present.

If a site genuinely requires something different, set `requestHeader` on that one app and explain why in your pull request.

## CI

### Pull request / push checks

Pull requests and pushes to `main` are checked by GitHub Actions (`ci.yml`, single job):

1. **Validate** - structural checks, regex syntax, source types
2. **Test** - verifies all app configs resolve to real APKs
3. **Generate** - normalizes, generates README, builds the release JSON
4. **Upload release JSON** - attaches `obtainium-emulation-pack-latest.json` to the workflow run as an artifact (kept 7 days), so reviewers can import a PR's pack without building it
5. **Diff check** - fails if generated files are out of date

All steps must pass before merging.

### The release JSON is not committed

`obtainium-emulation-pack-latest.json` is a build output. It is gitignored and published as an asset on each GitHub release, so the newest pack is always at `https://github.com/RJNY/Obtainium-Emulation-Pack/releases/latest/download/obtainium-emulation-pack-latest.json`. Don't commit it.

If your branch is older than this change, merging `main` gives you a one-time modify/delete conflict on that file. Resolve it with `git rm obtainium-emulation-pack-latest.json`.

### Scheduled tests

A separate workflow (`scheduled-test.yml`) runs daily at ~6 AM Central. It live-tests every app config and automatically creates GitHub issues for any failures. When a previously failing app starts passing again, the issue is auto-closed. You can dry-run this locally with `just test-cron`.

## Pre-Commit Checklist

Before committing, run `just build`, then verify:

- [ ] `just test` passes (all app configs resolve to downloadable APKs)
- [ ] `README.md` has been updated
- [ ] The README table shows a friendly application name (use `nameOverride` if not)
- [ ] The README table links to the correct homepage (use `urlOverride` if not)
- [ ] Apps that shouldn't be auto-installed are table-only via `meta.excludeFromExport: true`

## Available Commands

Run `just` to see all available commands. Recipes with `*args` accept `-h` for help.

| Command                       | Description                                                 |
| ----------------------------- | ----------------------------------------------------------- |
| `just add-app`                | Interactive CLI to add a new app                            |
| `just validate`               | Validate applications.json (structure, regex, source types) |
| `just normalize`              | Sort by category and name, order keys and backfill defaults |
| `just test`                   | Live-test all app configs resolve to downloadable APKs      |
| `just test AppName`           | Live-test a single app by name (partial match)              |
| `just test --verbose --apks`   | Live-test all apps with full APK URL details                |
| `just test-cron`              | Dry-run the scheduled test workflow (no issues created)     |
| `just generate`               | Generate all output files (README, release JSON)            |
| `just generate table`         | Generate the README table only                              |
| `just generate readme`        | Generate README (includes table)                            |
| `just generate json`          | Generate the release JSON only                              |
| `just build`                  | Test, validate, normalize, and generate all output files    |
| `just release`                | Tag, push, and create a GitHub release                      |

## Meta Field Reference

These fields in the `meta` object control how apps are processed:

| Field                 | Type   | Default | Description                                                                     |
| --------------------- | ------ | ------- | ------------------------------------------------------------------------------- |
| `excludeFromExport`   | bool   | `false` | Table-only: keep the README row and install link, omit from the release JSON.   |
| `excludeFromTable`    | bool   | `false` | Omit from the README table.                                                     |
| `nameOverride`        | string | `null`  | Override the display name in the README table.                                  |
| `urlOverride`         | string | `null`  | Override the homepage link in the README table.                                 |

### Table-only entries

`excludeFromExport: true` keeps an app in the README table with a working **Add to Obtainium!** link, but leaves it out of the release JSON.

Importing a release JSON installs everything in it, so this is the right setting whenever an app is worth listing but shouldn't land on every device:

- Beta, nightly, or otherwise unstable builds
- Apps that only function on one vendor's hardware (e.g. O2P Tweaks)
- Apps that modify system state, or bundle and install a second app that Obtainium can't see or update

This is a distribution decision, not a quality judgment. Table-only entries are still discoverable and still linked from every release.

## Categories

Apps are organized into categories that appear as sections in the README table:

| Category       | Description                                                      |
| -------------- | ---------------------------------------------------------------- |
| `Emulator`     | Console/handheld emulators (Dolphin, RetroArch, PPSSPP, etc.)    |
| `Frontend`     | Emulator launchers and game library managers (Daijisho, Pegasus) |
| `PC Emulation` | Windows/PC game layers (Winlator, etc.)                          |
| `Streaming`    | Game streaming clients (Moonlight, etc.)                         |
| `Track Only`   | Version tracking without APK downloads (drivers, meta-packages)  |
| `Utilities`    | Helper apps (Syncthing, OdinTools, LED controllers, etc.)        |

An app can belong to multiple categories.

## Choosing Where an App Ships

Use this decision tree:

1. **Should this app install on every device that imports the pack?**

   - No: Set `excludeFromExport: true` (table-only, see above) and stop here.
   - Yes: Continue to step 2

2. **Does it share an Android package ID with another app already in the pack?** (forks, nightly builds)
   - Yes: Set `excludeFromExport: true` on the one that shouldn't ship (usually the nightly). Obtainium cannot import two apps with the same ID.
   - No: It goes in the pack. This is the default, and it's correct even for device-specific apps.
