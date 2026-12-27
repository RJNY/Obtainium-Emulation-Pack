import importlib
import unittest
from unittest import mock

process = importlib.import_module("process-test-results")

RUN_URL = "https://example.com/run"


def _result(name: str = "Bifrost", passed: bool = True, repo_warnings: list[str] | None = None) -> dict:
    return {
        "app_name": name,
        "app_id": "com.example",
        "source": "GitHub",
        "url": "https://github.com/a/b",
        "passed": passed,
        "error": None if passed else "boom",
        "warnings": [],
        "repo_warnings": repo_warnings or [],
    }


def _issue(number: int, state: str, reason: str | None = None) -> dict:
    return {"number": number, "title": "x", "state": state, "stateReason": reason}


class IssueLookupTest(unittest.TestCase):
    def test_exact_title_match_only(self) -> None:
        issues = '[{"number": 1, "title": "[Repo Status] Eden Nightly"}, {"number": 2, "title": "[Repo Status] Eden"}]'
        completed = mock.Mock(returncode=0, stdout=issues)
        with mock.patch.object(process, "_run_gh", return_value=completed):
            found = process._find_issues(process.REPO_STATUS, "Eden")
        self.assertEqual([issue["number"] for issue in found], [2])

    def test_dismissed_means_closed_as_not_planned(self) -> None:
        self.assertTrue(process._was_dismissed([_issue(1, "CLOSED", "NOT_PLANNED")]))
        self.assertFalse(process._was_dismissed([_issue(1, "CLOSED", "COMPLETED")]))


class RepoStatusIssuesTest(unittest.TestCase):
    def _process(self, result: dict, existing: list[dict]) -> tuple[mock.Mock, mock.Mock]:
        with (
            mock.patch.object(process, "_find_issues", return_value=existing),
            mock.patch.object(process, "_create_issue") as create,
            mock.patch.object(process, "_close_issue") as close,
        ):
            process._process_repo_status([result], RUN_URL, dry_run=False)
        return create, close

    def test_opens_an_issue_for_a_repo_warning(self) -> None:
        create, close = self._process(_result(repo_warnings=["Repo is archived"]), [])
        create.assert_called_once()
        self.assertIn("Repo is archived", create.call_args.args[2])
        close.assert_not_called()

    def test_opens_even_when_the_app_passes(self) -> None:
        create, _ = self._process(_result(passed=True, repo_warnings=["Repo moved"]), [])
        create.assert_called_once()

    def test_does_not_duplicate_an_open_issue(self) -> None:
        create, _ = self._process(_result(repo_warnings=["Repo is archived"]), [_issue(7, "OPEN")])
        create.assert_not_called()

    def test_stays_closed_once_dismissed(self) -> None:
        create, _ = self._process(_result(repo_warnings=["Repo is archived"]), [_issue(7, "CLOSED", "NOT_PLANNED")])
        create.assert_not_called()

    def test_reopens_after_a_resolved_issue(self) -> None:
        create, _ = self._process(_result(repo_warnings=["Repo moved"]), [_issue(7, "CLOSED", "COMPLETED")])
        create.assert_called_once()

    def test_closes_when_the_warning_clears(self) -> None:
        create, close = self._process(_result(), [_issue(7, "OPEN")])
        create.assert_not_called()
        self.assertEqual(close.call_args.args[0], 7)

    def test_results_without_repo_warnings_field_are_skipped(self) -> None:
        result = _result()
        del result["repo_warnings"]
        create, close = self._process(result, [])
        create.assert_not_called()
        close.assert_not_called()


class FailureIssuesTest(unittest.TestCase):
    def _process(self, result: dict, existing: list[dict]) -> tuple[mock.Mock, mock.Mock]:
        with (
            mock.patch.object(process, "_find_issues", return_value=existing),
            mock.patch.object(process, "_create_issue") as create,
            mock.patch.object(process, "_close_issue") as close,
        ):
            process._process_failures([result], RUN_URL, dry_run=False)
        return create, close

    def test_opens_an_issue_for_a_failure(self) -> None:
        create, _ = self._process(_result(passed=False), [])
        self.assertEqual(create.call_args.args[0], process.FAILURE)
        self.assertIn("boom", create.call_args.args[2])

    def test_failure_reopens_even_after_not_planned(self) -> None:
        create, _ = self._process(_result(passed=False), [_issue(7, "CLOSED", "NOT_PLANNED")])
        create.assert_called_once()

    def test_closes_when_passing_again(self) -> None:
        _, close = self._process(_result(passed=True), [_issue(7, "OPEN")])
        self.assertEqual(close.call_args.args[0], 7)


if __name__ == "__main__":
    unittest.main()
