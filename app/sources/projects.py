"""An overview of the public projects, read from GitHub before the model starts.

It brings what most project questions need: descriptions, dates, READMEs, file names and
recent commits. Without it the model has to look these up one by one.
"""

import asyncio
import logging
import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from app.core import config
from app.sources.github import is_allowed_repository, is_github_configured
from app.sources.types import SourceEvent

logger = logging.getLogger(__name__)
_MARKUP = re.compile(r"<!--.*?-->|</?[a-zA-Z][^>]*>|!\[[^\]]*\]\([^)]*\)", re.DOTALL)
# Not found, or a repository without a commit.
_NOTHING_THERE = {404, 409}
_UNREADABLE = "could not be read just now"
_WORD = re.compile(r"[^\W_]+")
# The words of names such as DeepLearningPipeline, atlas-higgs-hybrid and BirdCLEF2026.
_NAME_PART = re.compile(r"[A-Z]?[a-z]+(?:[A-Z]{2,})?|[A-Z]+")
_LONGEST_NAME = 5  # words
# Parts of names that say nothing about which project a question means.
_COMMON_WORDS = {
    *("about", "agent", "analysis", "deep", "development", "framework"),
    *("learning", "level", "pipeline", "skills"),
}


@dataclass(frozen=True)
class Project:
    """A public repository. None stands for a part that could not be read."""

    full_name: str
    description: str
    language: str
    topics: tuple[str, ...]
    created: str
    pushed: str
    readme: str | None
    files: tuple[str, ...] | None
    commits: tuple[str, ...] | None


_cached: list[Project] | None = None
_cached_until = 0.0
_retry_at = 0.0
_lock = asyncio.Lock()


async def _get(client: httpx.AsyncClient, path: str) -> httpx.Response | None:
    """Read one address. None means that there is nothing there."""
    response = await client.get(path)
    if response.status_code in _NOTHING_THERE:
        return None
    # Redirects are not followed and count as errors, so a renamed or moved
    # repository cannot lead to one outside the portfolio.
    if not response.is_success:
        raise httpx.HTTPStatusError(
            f"GitHub answered {response.status_code} for {path}",
            request=response.request,
            response=response,
        )
    return response


async def _read_part[T](
    client: httpx.AsyncClient,
    path: str,
    read: Callable[[httpx.Response], T],
    empty: T,
) -> T | None:
    try:
        response = await _get(client, path)
        return empty if response is None else read(response)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
        logger.warning("Part of the overview of the projects is missing: %r", exc)
        return None


def _read_readme(response: httpx.Response) -> str:
    return _MARKUP.sub("", response.text).strip()


def _read_files(response: httpx.Response) -> tuple[str, ...]:
    return tuple(
        entry["path"] for entry in response.json()["tree"] if entry["type"] == "blob"
    )


def _read_commits(response: httpx.Response) -> tuple[str, ...]:
    commits = []
    for item in response.json():
        login = (item["author"] or {}).get("login")
        if login is None:
            # GitHub knows no account for the email address of this commit.
            author = "unknown author"
        elif login.casefold() == config.GITHUB_USERNAME.casefold():
            author = "Filip"
        else:
            author = "someone else"
        title = item["commit"]["message"].partition("\n")[0]
        commits.append(f"{item['commit']['committer']['date'][:10]}, {author}: {title}")
    return tuple(commits)


async def _read_project(
    client: httpx.AsyncClient, repository: dict[str, Any]
) -> Project:
    path = f"/repos/{repository['full_name']}"
    commits = f"{path}/commits?per_page={config.GITHUB_OVERVIEW_COMMITS}"
    readme, files, latest = await asyncio.gather(
        _read_part(client, f"{path}/readme", _read_readme, ""),
        _read_part(client, f"{path}/git/trees/HEAD?recursive=1", _read_files, ()),
        _read_part(client, commits, _read_commits, ()),
    )
    return Project(
        full_name=repository["full_name"],
        description=repository["description"] or "none",
        language=repository["language"] or "unknown",
        topics=tuple(repository.get("topics", ())),
        created=repository["created_at"][:10],
        pushed=_last_push(repository)[:10],
        readme=readme,
        files=files,
        commits=latest,
    )


def _unreadable_project(full_name: str) -> Project:
    return Project(
        full_name=full_name,
        description=_UNREADABLE,
        language="unknown",
        topics=(),
        created="unknown",
        pushed="unknown",
        readme=None,
        files=None,
        commits=None,
    )


def _last_push(repository: dict[str, Any]) -> str:
    """A repository that is still empty may have no date of a push."""
    return repository["pushed_at"] or repository["created_at"]


async def _fetch_projects() -> list[Project]:
    """Read the owner's public repositories and the shared ones, and no others."""
    async with httpx.AsyncClient(
        base_url=config.GITHUB_API_URL,
        headers={
            "Authorization": f"Bearer {config.GITHUB_PERSONAL_ACCESS_TOKEN}",
            "Accept": "application/vnd.github.raw+json",
        },
        timeout=config.GITHUB_OVERVIEW_TIMEOUT,
        # Every request at once: waiting for a free connection takes longer.
        limits=httpx.Limits(max_connections=100),
    ) as client:
        own, *shared = await asyncio.gather(
            _get(client, f"/users/{config.GITHUB_USERNAME}/repos?per_page=100"),
            *(
                _read_part(
                    client, f"/repos/{r.owner}/{r.name}", httpx.Response.json, {}
                )
                for r in config.SHARED_REPOSITORIES
            ),
        )
        if own is None:
            raise ValueError(f"GitHub does not know {config.GITHUB_USERNAME}.")
        repositories = [
            repository
            for repository in [*own.json(), *filter(None, shared)]
            # Checked here as well, whatever GitHub returned.
            if repository["private"] is False
            and is_allowed_repository(repository["full_name"])
            and not repository["fork"]
        ]
        repositories.sort(key=_last_push, reverse=True)
        projects = await asyncio.gather(
            *(_read_project(client, repository) for repository in repositories)
        )
    # The model takes the list for complete, so a gap has to be visible.
    missing = [
        _unreadable_project(f"{repository.owner}/{repository.name}")
        for repository, found in zip(config.SHARED_REPOSITORIES, shared, strict=True)
        if found is None
    ]
    return [*projects, *missing]


async def get_projects() -> list[Project] | None:
    """Return the projects, or None when they could not be read."""
    global _cached, _cached_until, _retry_at

    async with _lock:
        now = time.monotonic()
        if _cached is not None and now < _cached_until:
            return _cached
        if now < _retry_at:
            return None
        try:
            async with asyncio.timeout(config.GITHUB_OVERVIEW_TIMEOUT):
                _cached = await _fetch_projects()
        except Exception:
            logger.exception("Could not read the overview of the projects")
            _retry_at = time.monotonic() + config.GITHUB_RETRY_DELAY
            return None
        complete = all(
            part is not None
            for project in _cached
            for part in (project.readme, project.files, project.commits)
        )
        _cached_until = time.monotonic() + (
            config.GITHUB_OVERVIEW_LIFETIME if complete else config.GITHUB_RETRY_DELAY
        )
        return _cached


def _plain(text: str) -> str:
    """Drop accents, so that Kraków is found as Krakow."""
    parts = unicodedata.normalize("NFKD", text)
    return "".join(part for part in parts if not unicodedata.combining(part))


def find_mentioned(text: str, projects: list[Project]) -> list[Project]:
    """Find the projects that a text names, in full or by a part of the name.

    A miss costs little: the project is still in the overview, only shorter.
    """
    words = _WORD.findall(_plain(text).casefold())
    # Names of several words, written apart: "deep learning pipeline".
    runs = {
        "".join(words[start:end])
        for start in range(len(words))
        for end in range(start + 1, start + _LONGEST_NAME + 1)
    }
    found = []
    for project in projects:
        name = _plain(project.full_name.partition("/")[2])
        parts = [part.casefold() for part in _NAME_PART.findall(name)]
        distinctive = [p for p in parts if len(p) >= 4 and p not in _COMMON_WORDS]
        if "".join(_WORD.findall(name.casefold())) in runs or any(
            word.startswith(part) for word in words for part in distinctive
        ):
            found.append(project)
    return found


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else f"{text[:limit]} [cut off here]"


def _describe(project: Project, in_full: bool) -> str:
    lines = [
        f"## {project.full_name}",
        f"URL: https://github.com/{project.full_name}",
        f"Description: {project.description}",
        f"Language: {project.language}. Topics: {', '.join(project.topics) or 'none'}.",
        f"Created {project.created}, last push {project.pushed}.",
    ]
    if project.commits is None:
        lines.append(f"Latest commits: {_UNREADABLE}")
    else:
        lines.append("Latest commits:")
        lines += [f"- {commit}" for commit in project.commits]
    if in_full:
        files = _UNREADABLE if project.files is None else ", ".join(project.files)
        lines.append(f"Files: {_shorten(files, config.GITHUB_FILES_CHARACTERS)}")
    limit = (
        config.GITHUB_README_CHARACTERS if in_full else config.GITHUB_EXCERPT_CHARACTERS
    )
    readme = _UNREADABLE if project.readme is None else project.readme or "none"
    lines.append(f"README:\n{_shorten(readme, limit)}")
    return "\n".join(lines)


def format_projects(
    projects: list[Project], question: str, earlier: list[str] | None = None
) -> str:
    """Write the overview, with more about the projects the question is about."""
    mentioned = find_mentioned(question, projects)
    for text in reversed(earlier or []):
        if mentioned:
            break
        mentioned = find_mentioned(text, projects)
    mentioned = mentioned[: config.GITHUB_FULL_READMES]
    return "\n\n".join(
        _describe(project, project in mentioned)
        for project in [*mentioned, *(p for p in projects if p not in mentioned)]
    )


async def read_projects(
    question: str,
    earlier: list[str],
    report: Callable[[SourceEvent], None],
) -> str | None:
    """Report and read the overview. None means that it could not be read."""
    if not is_github_configured():
        return ""
    report(SourceEvent(kind="github", state="reading"))
    try:
        projects = await get_projects()
    finally:
        report(SourceEvent(kind="github", state="done"))
    if projects is None:
        return None
    return format_projects(projects, question, earlier)
