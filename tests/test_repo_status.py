import importlib
import unittest

live_test = importlib.import_module("test-apps")


class RepoStatusWarningsTest(unittest.TestCase):
    def test_same_repo_has_no_warnings(self) -> None:
        self.assertEqual(live_test._repo_status_warnings({"full_name": "owner/repo"}, "owner", "repo"), [])

    def test_case_only_difference_is_not_a_move(self) -> None:
        self.assertEqual(live_test._repo_status_warnings({"full_name": "Owner/Repo"}, "owner", "repo"), [])

    def test_moved_repo(self) -> None:
        warnings = live_test._repo_status_warnings({"full_name": "new-owner/repo"}, "owner", "repo")
        self.assertEqual(len(warnings), 1)
        self.assertIn("new-owner/repo", warnings[0])

    def test_archived_repo(self) -> None:
        warnings = live_test._repo_status_warnings({"full_name": "owner/repo", "archived": True}, "owner", "repo")
        self.assertEqual(len(warnings), 1)
        self.assertIn("archived", warnings[0])


if __name__ == "__main__":
    unittest.main()
