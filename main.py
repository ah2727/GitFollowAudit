#!/usr/bin/env python3
"""Report GitHub accounts the authenticated user follows that do not follow back."""

import argparse
import csv
import io
import json
import os
import sys
from typing import Any

import requests
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

try:
    from dotenv import load_dotenv
except ImportError:  # Optional dependency; environment variables still work.
    load_dotenv = None


API_URL = "https://api.github.com"
REQUEST_TIMEOUT = 15


class GitHubError(Exception):
    """An expected, user-facing GitHub or network error."""


def fetch_usernames(session: requests.Session, endpoint: str) -> dict[str, str]:
    """Fetch every account from a GitHub paginated user relationship endpoint."""
    usernames: dict[str, str] = {}
    page = 1

    while True:
        try:
            response = session.get(
                f"{API_URL}{endpoint}",
                params={"per_page": 100, "page": page},
                timeout=REQUEST_TIMEOUT,
            )
        except requests.exceptions.Timeout as exc:
            raise GitHubError("The GitHub request timed out. Please try again.") from exc
        except requests.exceptions.RequestException as exc:
            raise GitHubError(f"Network error while contacting GitHub: {exc}") from exc

        if response.status_code == 401:
            raise GitHubError("GitHub rejected the token. Check that it is valid and not expired.")
        if response.status_code == 403:
            remaining = response.headers.get("X-RateLimit-Remaining")
            if remaining == "0":
                reset = response.headers.get("X-RateLimit-Reset")
                suffix = f" (reset time: {reset})" if reset else ""
                raise GitHubError(f"GitHub API rate limit exceeded{suffix}.")
            raise GitHubError("GitHub denied the request. Check the token's permissions.")
        if response.status_code == 404:
            raise GitHubError("GitHub could not find the requested account relationship endpoint.")
        if response.status_code >= 400:
            raise GitHubError(
                f"GitHub API request failed with HTTP {response.status_code}."
            )

        try:
            payload: Any = response.json()
        except ValueError as exc:
            raise GitHubError("GitHub returned an invalid response.") from exc
        if not isinstance(payload, list):
            raise GitHubError("GitHub returned an unexpected response.")

        for account in payload:
            if isinstance(account, dict) and isinstance(account.get("login"), str):
                login = account["login"]
                usernames.setdefault(login.casefold(), login)

        # Link metadata normally tells us when to stop. A full page without links
        # may still have another page, so continue until a short/empty page there.
        if "next" not in response.links and len(payload) < 100:
            return usernames
        page += 1


def build_results(following: dict[str, str], followers: dict[str, str]) -> dict[str, list[str]]:
    # Compare the logins themselves rather than relying on callers to have
    # pre-normalized dictionary keys. GitHub usernames are case-insensitive.
    following_by_login: dict[str, str] = {}
    for login in following.values():
        following_by_login.setdefault(login.casefold(), login)
    followers_by_login: dict[str, str] = {}
    for login in followers.values():
        followers_by_login.setdefault(login.casefold(), login)

    following_keys = set(following_by_login)
    follower_keys = set(followers_by_login)
    return {
        "Not following back": sorted(
            (following_by_login[key] for key in following_keys - follower_keys),
            key=str.casefold,
        ),
        "You don't follow back": sorted(
            (followers_by_login[key] for key in follower_keys - following_keys),
            key=str.casefold,
        ),
        "Mutual": sorted(
            (following_by_login[key] for key in following_keys & follower_keys),
            key=str.casefold,
        ),
    }


def print_terminal(results: dict[str, list[str]]) -> None:
    """Print the simple text report used by --plain."""
    for category, usernames in results.items():
        print(f"{category} ({len(usernames)}):")
        for username in usernames:
            print(f"  {username}")
        print()


def print_rich(results: dict[str, list[str]], console: Console | None = None) -> None:
    """Render a terminal-width-aware report for interactive terminal use."""
    console = console or Console()
    console.print(
        Panel.fit(
            "[bold white]GITHUB FOLLOW AUDIT[/bold white]\n"
            "[dim]Your follower relationships, at a glance[/dim]",
            border_style="bright_blue",
            padding=(1, 3),
        )
    )

    mutual_count = len(results["Mutual"])
    following_count = len(results["Not following back"]) + mutual_count
    followers_count = len(results["You don't follow back"]) + mutual_count
    summary = Table.grid(padding=(0, 2))
    summary.add_column(style="bold cyan")
    summary.add_column(justify="right", style="bold")
    summary.add_row("Following", str(following_count))
    summary.add_row("Followers", str(followers_count))
    summary.add_row("Mutual", str(mutual_count))
    console.print(Panel(summary, title="[bold]Summary[/bold]", border_style="cyan"))

    styles = {
        "Not following back": "red",
        "You don't follow back": "yellow",
        "Mutual": "green",
    }
    for category, usernames in results.items():
        table = Table(
            title=f"{category} ({len(usernames)})",
            title_style=f"bold {styles[category]}",
            header_style="bold",
            border_style=styles[category],
            expand=True,
        )
        table.add_column("GitHub username", overflow="fold")
        if usernames:
            for username in usernames:
                table.add_row(username)
        else:
            table.add_row("[dim]None[/dim]")
        console.print(table)


def render_json(results: dict[str, list[str]]) -> str:
    return json.dumps(
        {category: {"total": len(usernames), "usernames": usernames}
         for category, usernames in results.items()},
        indent=2,
    )


def render_csv(results: dict[str, list[str]]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["result", "username"])
    for category, usernames in results.items():
        for username in usernames:
            writer.writerow([category, username])
    return output.getvalue()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find GitHub accounts you follow that do not follow you back."
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--json", action="store_true", help="Output results as JSON.")
    modes.add_argument("--csv", action="store_true", help="Output results as CSV.")
    modes.add_argument(
        "--plain",
        action="store_true",
        help="Use plain text instead of the Rich terminal report.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if load_dotenv is not None:
        load_dotenv()
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("Error: GITHUB_TOKEN is not set.", file=sys.stderr)
        return 1

    session = requests.Session()
    session.headers.update(
        {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        }
    )
    interactive = not (args.json or args.csv or args.plain)
    console = Console() if interactive else None
    if console:
        console.print(
            Panel.fit(
                "[bold white]GITHUB FOLLOW AUDIT[/bold white]\n"
                "[dim]Collecting your GitHub relationships…[/dim]",
                border_style="bright_blue",
                padding=(1, 3),
            )
        )

    try:
        if console:
            with console.status("Fetching followers…", spinner="dots"):
                followers = fetch_usernames(session, "/user/followers")
            with console.status("Fetching following…", spinner="dots"):
                following = fetch_usernames(session, "/user/following")
        else:
            followers = fetch_usernames(session, "/user/followers")
            following = fetch_usernames(session, "/user/following")
        results = build_results(following, followers)
    except GitHubError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(render_json(results))
    elif args.csv:
        print(render_csv(results), end="")
    elif args.plain:
        print_terminal(results)
    else:
        print_rich(results, console)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
