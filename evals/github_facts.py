"""Facts that change over time, read from GitHub's public API without a token."""

import json
import urllib.error
import urllib.request
from datetime import UTC, datetime
from typing import Any

USERNAME = "fjarmula"
API = "https://api.github.com"
README_LIMIT = 6_000
EMPTY_REPOSITORY_STATUS = 409


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "about-me-evals"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def load_facts(readmes: set[str], now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    month_start = now.strftime("%Y-%m-01T00:00:00Z")
    repos = [
        repo
        for repo in json.loads(fetch(f"{API}/users/{USERNAME}/repos?per_page=100"))
        if not repo["fork"]
    ]
    this_month = [
        repo["name"]
        for repo in repos
        if repo["pushed_at"] >= month_start and has_commits(repo["name"], month_start)
    ]
    return {
        "today": now.date().isoformat(),
        "repositories": [
            {
                key: repo[key]
                for key in (
                    "name",
                    "description",
                    "language",
                    "created_at",
                    "pushed_at",
                )
            }
            for repo in sorted(repos, key=lambda repo: repo["pushed_at"], reverse=True)
        ],
        # "Latest" can fairly mean the newest project or the one changed last.
        "latest": sorted(
            {
                max(repos, key=lambda repo: repo["created_at"])["name"],
                max(repos, key=lambda repo: repo["pushed_at"])["name"],
            }
        ),
        "this_month": this_month,
        "readmes": {name: load_readme(name) for name in sorted(readmes)},
    }


def has_commits(name: str, since: str) -> bool:
    url = f"{API}/repos/{USERNAME}/{name}/commits?since={since}&per_page=1"
    try:
        return bool(json.loads(fetch(url)))
    except urllib.error.HTTPError as error:
        if error.code == EMPTY_REPOSITORY_STATUS:
            return False
        raise


def load_readme(name: str) -> str:
    url = f"https://raw.githubusercontent.com/{USERNAME}/{name}/HEAD/README.md"
    return fetch(url).decode("utf-8")[:README_LIMIT]


def describe(facts: dict[str, Any], readmes: list[str]) -> str:
    """Write the facts as text a judge can compare an answer with."""
    lines = [
        f"Today is {facts['today']}.",
        "All public repositories, last changed first:",
    ]
    for repo in facts["repositories"]:
        lines.append(
            f"- {repo['name']} ({repo['language']}, created {repo['created_at'][:10]}, "
            f"last push {repo['pushed_at'][:10]}): {repo['description'] or 'no description'}"
        )
    lines.append(
        "Repositories with commits this month: "
        + (", ".join(facts["this_month"]) or "none")
    )
    for name in readmes:
        lines.append(f"\nREADME of {name} (may be cut off):\n{facts['readmes'][name]}")
    return "\n".join(lines)
