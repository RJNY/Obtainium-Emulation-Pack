#!/usr/bin/env python3
"""Process test-apps.py JSON output and manage GitHub issues.

Opens an issue when an app fails or its repo moves or is archived, and closes it once that clears.
Designed to run in GitHub Actions as part of the scheduled test workflow.
"""

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from typing import Any

from help_formatter import StyledHelpFormatter


@dataclass(frozen=True)
class IssueKind:
    label: str
    label_description: str
    color: str
    title_prefix: str

    def title(self, app_name: str) -> str:
        return f"{self.title_prefix} {app_name}"


FAILURE = IssueKind(
    "automated-test-failure",
    "Automatically created when a scheduled app test fails",
    "d93f0b",
    "[Automated Test Failure]",
)
REPO_STATUS = IssueKind(
    "automated-repo-status",
    "Automatically created when an app's repo moves or is archived",
    "fbca04",
    "[Repo Status]",
)


def _run_gh(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
    )


def _parse_gh_json(result: subprocess.CompletedProcess) -> list | None:
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return None


def _ensure_label_exists(kind: IssueKind) -> None:
    result = _run_gh(["label", "list", "--search", kind.label, "--json", "name"])
    labels = _parse_gh_json(result) or []
    if not any(label["name"] == kind.label for label in labels):
        _run_gh(["label", "create", kind.label, "--description", kind.label_description, "--color", kind.color])


def _find_issues(kind: IssueKind, app_name: str) -> list[dict[str, Any]]:
    """Issues of this kind whose title is exactly this app's, so "Eden" never matches "Eden Nightly"."""
    title = kind.title(app_name)
    result = _run_gh(
        [
            "issue",
            "list",
            "--label",
            kind.label,
            "--state",
            "all",
            "--search",
            f"{title} in:title",
            "--json",
            "number,title,state,stateReason",
        ]
    )
    return [issue for issue in _parse_gh_json(result) or [] if issue.get("title") == title]


def _open_issue_number(issues: list[dict[str, Any]]) -> int | None:
    return next((issue["number"] for issue in issues if issue.get("state") == "OPEN"), None)


def _was_dismissed(issues: list[dict[str, Any]]) -> bool:
    """Closing as "not planned" means the maintainer chose to keep the app as is."""
    return any(issue.get("state") == "CLOSED" and issue.get("stateReason") == "NOT_PLANNED" for issue in issues)


def _details_table(app: dict[str, Any], extra_rows: list[tuple[str, str]]) -> str:
    rows = [("App ID", f"`{app['app_id']}`"), ("Source", app["source"]), ("URL", app["url"]), *extra_rows]
    lines = ["| Field | Value |", "|-------|-------|", *(f"| {name} | {value} |" for name, value in rows)]
    return "\n".join(lines) + "\n\n"


def _failure_body(app: dict[str, Any], run_url: str) -> str:
    body = f"The scheduled test run detected a failure for **{app['app_name']}**.\n\n"
    body += _details_table(app, [("Error", app.get("error", "unknown"))])
    if app.get("warnings"):
        body += "**Warnings:**\n" + "".join(f"- {w}\n" for w in app["warnings"]) + "\n"
    return body + f"[Workflow run]({run_url})\n"


def _repo_status_body(app: dict[str, Any], run_url: str) -> str:
    body = f"The scheduled test run found a problem with **{app['app_name']}**'s repo.\n\n"
    body += _details_table(app, [])
    body += "".join(f"- {w}\n" for w in app["repo_warnings"]) + "\n"
    body += (
        "A moved repo still works through a redirect: update `url` (and `author`) in the app's file in `src/apps/`. "
        "An archived repo gets no new releases: keep the app or remove it.\n\n"
        "This issue closes on its own once the warning clears. To keep the app as it is, close this issue as "
        "**not planned** and it won't reopen.\n\n"
    )
    return body + f"[Workflow run]({run_url})\n"


def _create_issue(kind: IssueKind, app_name: str, body: str) -> None:
    title = kind.title(app_name)
    _run_gh(["issue", "create", "--title", title, "--body", body, "--label", kind.label])
    print(f"  Created issue: {title}")


def _close_issue(issue_number: int, app_name: str, comment: str) -> None:
    _run_gh(["issue", "close", str(issue_number), "--comment", comment])
    print(f"  Closed issue #{issue_number}: {app_name}")


def _process_failures(results: list[dict[str, Any]], run_url: str, dry_run: bool) -> None:
    for app in results:
        name = app["app_name"]
        if dry_run:
            action = "create" if not app["passed"] else "check/close"
            print(f"  Would {action} failure issue for: {name}")
            continue
        open_issue = _open_issue_number(_find_issues(FAILURE, name))
        if not app["passed"] and open_issue:
            print(f"  Skipped {name}: open issue #{open_issue} already exists")
        elif not app["passed"]:
            _create_issue(FAILURE, name, _failure_body(app, run_url))
        elif open_issue:
            comment = f"**{name}** is passing again in the latest scheduled test run.\n\n[Workflow run]({run_url})"
            _close_issue(open_issue, name, comment)


def _process_repo_status(results: list[dict[str, Any]], run_url: str, dry_run: bool) -> None:
    for app in results:
        name = app["app_name"]
        repo_warnings = app.get("repo_warnings", [])
        if dry_run:
            if repo_warnings:
                print(f"  Would create repo status issue for: {name} ({'; '.join(repo_warnings)})")
            continue
        issues = _find_issues(REPO_STATUS, name)
        open_issue = _open_issue_number(issues)
        if repo_warnings and not open_issue and not _was_dismissed(issues):
            _create_issue(REPO_STATUS, name, _repo_status_body(app, run_url))
        elif not repo_warnings and open_issue:
            comment = (
                f"**{name}**'s repo warning cleared in the latest scheduled test run.\n\n[Workflow run]({run_url})"
            )
            _close_issue(open_issue, name, comment)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Process test results JSON and manage GitHub issues.",
        formatter_class=StyledHelpFormatter,
    )
    parser.add_argument(
        "results_file",
        help="Path to test-results.json from test-apps.py --json",
    )
    parser.add_argument(
        "--run-url",
        default="",
        help="URL of the GitHub Actions workflow run",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned actions without creating or closing issues",
    )
    args = parser.parse_args()

    try:
        with open(args.results_file, encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, FileNotFoundError) as e:
        print(f"Error loading results file: {e}")
        return 1

    if "error" in data:
        print(f"Test run error: {data['error']}")
        return 1

    results = data.get("results", [])
    if not results:
        print("No test results to process.")
        return 0

    dry_run = args.dry_run

    if dry_run:
        print("DRY RUN: no issues will be created or closed\n")
    else:
        _ensure_label_exists(FAILURE)
        _ensure_label_exists(REPO_STATUS)

    summary = data.get("summary", {})
    failed = sum(1 for r in results if not r["passed"])
    print(f"Processing {summary.get('total', len(results))} results: {len(results) - failed} passed, {failed} failed")

    _process_failures(results, args.run_url, dry_run)
    _process_repo_status(results, args.run_url, dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
