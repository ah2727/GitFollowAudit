import contextlib
import csv
import io
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main
from main import build_results


class BuildResultsTests(unittest.TestCase):
    def test_identifies_non_followers_and_other_relationships(self):
        following = {
            "alice": "Alice",
            "bob": "Bob",
            "case-sensitive": "CaseSensitive",
            "shared": "Shared",
        }
        followers = {
            "bob": "bOb",
            "case-sensitive": "casesensitive",
            "shared": "Shared",
            "outsider": "Outsider",
        }

        self.assertEqual(
            build_results(following, followers),
            {
                "Not following back": ["Alice"],
                "You don't follow back": ["Outsider"],
                "Mutual": ["Bob", "CaseSensitive", "Shared"],
            },
        )

    def test_comparison_is_case_insensitive_even_when_mapping_keys_are_not_normalized(self):
        following = {"Alice": "Alice"}
        followers = {"alice": "alice"}

        self.assertEqual(
            build_results(following, followers),
            {
                "Not following back": [],
                "You don't follow back": [],
                "Mutual": ["Alice"],
            },
        )


class FakeResponse:
    def __init__(self, payload, links=None, status_code=200):
        self._payload = payload
        self.links = links or {}
        self.status_code = status_code
        self.headers = {}

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.headers = {}
        self.responses = responses
        self.calls = []

    def get(self, url, params, timeout):
        endpoint = url.removeprefix(main.API_URL)
        self.calls.append((endpoint, params, timeout))
        return self.responses[(endpoint, params["page"])]


class OutputModeTests(unittest.TestCase):
    def make_session(self):
        return FakeSession(
            {
                ("/user/followers", 1): FakeResponse(
                    [{"login": "bOb"}], links={"next": {"url": "page2"}}
                ),
                ("/user/followers", 2): FakeResponse([{"login": "Outsider"}]),
                ("/user/following", 1): FakeResponse(
                    [{"login": "Bob"}, {"login": "Alice"}]
                ),
            }
        )

    def run_cli(self, mode=None, responses=None):
        session = FakeSession(responses) if responses is not None else self.make_session()
        stdout, stderr = io.StringIO(), io.StringIO()
        argv = ["main.py"] + ([mode] if mode else [])
        with (
            patch.object(sys, "argv", argv),
            patch.dict(os.environ, {"GITHUB_TOKEN": "test-token"}),
            patch.object(main, "load_dotenv", None),
            patch.object(main.requests, "Session", return_value=session),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            return_code = main.main()
        return return_code, stdout.getvalue(), stderr.getvalue(), session

    def test_default_mode_renders_rich_header_summary_and_relationship_tables(self):
        code, output, error, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertEqual(error, "")
        for expected in (
            "GITHUB FOLLOW AUDIT", "Summary", "Following", "Followers", "Mutual",
            "Not following back (1)", "You don't follow back (1)", "Mutual (1)",
            "Alice", "Outsider", "Bob",
        ):
            self.assertIn(expected, output)

    def test_plain_mode_has_relationships_without_rich_panel(self):
        code, output, error, _ = self.run_cli("--plain")
        self.assertEqual(code, 0)
        self.assertEqual(error, "")
        self.assertIn("Not following back (1):", output)
        self.assertIn("  Alice", output)
        self.assertNotIn("GITHUB FOLLOW AUDIT", output)
        self.assertNotIn("╭", output)

    def test_json_mode_is_clean_machine_readable_stdout(self):
        code, output, error, session = self.run_cli("--json")
        self.assertEqual(code, 0)
        self.assertEqual(error, "")
        data = json.loads(output)
        self.assertEqual(data["Mutual"], {"total": 1, "usernames": ["Bob"]})
        self.assertEqual(data["Not following back"]["usernames"], ["Alice"])
        self.assertNotIn("GITHUB FOLLOW AUDIT", output)
        self.assertNotIn("Fetching", output)
        self.assertNotIn("\x1b[", output)
        self.assertEqual(session.headers["Authorization"], "Bearer test-token")

    def test_csv_mode_is_clean_machine_readable_stdout(self):
        code, output, error, _ = self.run_cli("--csv")
        self.assertEqual(code, 0)
        self.assertEqual(error, "")
        rows = list(csv.reader(io.StringIO(output)))
        self.assertEqual(rows[0], ["result", "username"])
        self.assertIn(["Not following back", "Alice"], rows)
        self.assertIn(["You don't follow back", "Outsider"], rows)
        self.assertNotIn("GITHUB FOLLOW AUDIT", output)
        self.assertNotIn("Fetching", output)
        self.assertNotIn("\x1b[", output)

    def test_pagination_uses_100_per_page_and_follows_next_link(self):
        _, _, _, session = self.run_cli("--plain")
        calls = [call for call in session.calls if call[0] == "/user/followers"]
        self.assertEqual(
            [call[1] for call in calls],
            [{"per_page": 100, "page": 1}, {"per_page": 100, "page": 2}],
        )
        self.assertTrue(all(call[2] == main.REQUEST_TIMEOUT for call in session.calls))

    def test_github_authentication_error_keeps_stdout_clean(self):
        responses = {("/user/followers", 1): FakeResponse([], status_code=401)}
        code, output, error, _ = self.run_cli("--json", responses)
        self.assertEqual(code, 1)
        self.assertEqual(output, "")
        self.assertIn("rejected the token", error)

    def test_github_api_error_is_reported_to_stderr_without_stdout(self):
        responses = {("/user/followers", 1): FakeResponse([], status_code=500)}
        code, output, error, _ = self.run_cli("--csv", responses)
        self.assertEqual(code, 1)
        self.assertEqual(output, "")
        self.assertIn("HTTP 500", error)


if __name__ == "__main__":
    unittest.main()
