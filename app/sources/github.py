import asyncio
import json
import logging
import re
import time
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool, ToolException
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.core import config

logger = logging.getLogger(__name__)
_cached_tools: list[BaseTool] | None = None
_cache_lock = asyncio.Lock()
_retry_at = 0.0
_UNREADABLE = (
    "GitHub could not be read just now. Say so briefly if the answer needs it; "
    "do not say that the information does not exist. Do not call GitHub tools again "
    "for this question."
)
_ALLOWED_TOOLS = {
    "get_commit",
    "get_file_contents",
    "get_latest_release",
    "get_release_by_tag",
    "get_tag",
    "list_branches",
    "list_commits",
    "list_releases",
    "list_tags",
    "search_code",
    "search_repositories",
}
_SEARCH_TOOLS = {"search_code", "search_repositories"}
_SCOPE = re.compile(r"(?:repo|org|user):", re.IGNORECASE)
_QUALIFIER = re.compile(r"(repo|org|user):([\w.-]+)(?:/([\w.-]+))?", re.IGNORECASE)
_NAME = re.compile(r"[A-Za-z0-9._-]+")
_LINK = re.compile(r"https?://\S+")


def is_github_configured() -> bool:
    return bool(config.GITHUB_PERSONAL_ACCESS_TOKEN and config.GITHUB_USERNAME)


def create_github_client() -> MultiServerMCPClient:
    return MultiServerMCPClient(
        {
            "github": {
                "transport": "streamable_http",
                "url": config.GITHUB_MCP_URL,
                "headers": {
                    "Authorization": f"Bearer {config.GITHUB_PERSONAL_ACCESS_TOKEN}",
                    "X-MCP-Toolsets": "repos",
                    "X-MCP-Readonly": "true",
                },
            }
        }
    )


def _shared_repository(name: str) -> config.SharedRepository | None:
    for repository in config.SHARED_REPOSITORIES:
        if repository.name.casefold() == name.casefold():
            return repository
    return None


def _is_allowed(full_name: str) -> bool:
    owner, _, name = full_name.casefold().partition("/")
    if owner == config.GITHUB_USERNAME.casefold():
        return True
    shared = _shared_repository(name)
    return shared is not None and owner == shared.owner.casefold()


def _split_query(query: str) -> tuple[str, list[str], list[str]]:
    """Separate a search from the repositories it names, refusing any other scope.

    Returns the remaining search, the portfolio owner's scopes and the shared ones.
    Scopes are written again from the config, never copied from the model.
    """
    if re.search(r"\b(?:OR|NOT)\b", query, re.IGNORECASE):
        raise ToolException("OR and NOT are not allowed in portfolio searches.")
    if "\\" in query or query.count('"') % 2:
        raise ToolException("Search queries need matching quotes and no backslashes.")

    username = config.GITHUB_USERNAME
    words, own, shared = [], [], []
    for word in query.split():
        if not _SCOPE.search(word):
            words.append(word)
            continue
        match = _QUALIFIER.fullmatch(word)
        kind, owner, name = match.groups() if match else ("", "", None)
        if kind.lower() in {"user", "org"} and name is None:
            if owner.casefold() == username.casefold():
                own.append(f"user:{username}")
                continue
        elif kind.lower() == "repo" and name and _is_allowed(f"{owner}/{name}"):
            repository = _shared_repository(name)
            if repository:
                shared.append(f"repo:{repository.owner}/{repository.name}")
            else:
                own.append(f"repo:{username}/{name}")
            continue
        raise ToolException("GitHub searches are limited to the portfolio projects.")
    return " ".join(words), list(dict.fromkeys(own)), list(dict.fromkeys(shared))


def _search_queries(tool_name: str, query: str) -> list[str]:
    search, own, shared = _split_query(query)
    # A search for the owner's account alone means all of Filip's projects.
    if not shared and all(scope.startswith("user:") for scope in own):
        own = [f"user:{config.GITHUB_USERNAME}"]
        shared = [f"repo:{r.owner}/{r.name}" for r in config.SHARED_REPOSITORIES]
    if tool_name == "search_code":
        # Code search cannot mix an account with another owner's repository.
        scopes = [" ".join(own), *shared]
    else:
        scopes = [" ".join([*own, *shared])]
    return [f"{scope} {search}".strip() for scope in scopes if scope]


def restrict_arguments(
    tool: BaseTool, arguments: dict[str, Any]
) -> list[dict[str, Any]]:
    """Return the calls to make, each limited to the portfolio's repositories."""
    restricted = dict(arguments)
    if tool.name in _SEARCH_TOOLS:
        query = str(restricted.get("query", ""))
        return [
            {**restricted, "query": scoped}
            for scoped in _search_queries(tool.name, query)
        ]

    schema = tool.args_schema
    properties = (
        schema.get("properties", {})
        if isinstance(schema, dict)
        else schema.model_json_schema().get("properties", {})
    )
    name = ""
    if "repo" in restricted:
        name = str(restricted["repo"])
        if not _NAME.fullmatch(name) or name in {".", ".."}:
            raise ToolException("Give the repository name alone, without an owner.")
    for field in ("path", "sha", "ref", "tag"):
        value = str(restricted.get(field, "")).lower()
        if ".." in re.split(r"[/\\]", value) or "%2e" in value or "%2f" in value:
            raise ToolException(f"'{field}' must stay inside the repository.")
    if "owner" in properties:
        shared = _shared_repository(name)
        restricted["owner"] = shared.owner if shared else config.GITHUB_USERNAME

    return [restricted]


async def _call(tool: BaseTool, arguments: dict[str, Any]) -> Any:
    # The MCP tool would otherwise return its errors as if they were results.
    strict = tool.model_copy(update={"handle_tool_error": False})
    try:
        async with asyncio.timeout(config.GITHUB_CALL_TIMEOUT):
            return await strict.ainvoke(arguments)
    except ToolException as exc:
        # GitHub's errors can link to account settings; visitors must not see that.
        raise ToolException(_LINK.sub("[link]", str(exc))) from exc
    except Exception as exc:
        # Any other error would end the whole answer.
        logger.warning("GitHub tool %s failed", tool.name, exc_info=True)
        raise ToolException(_UNREADABLE) from exc


def _read_results(content: Any) -> dict[str, Any]:
    """Parse a search result and drop whatever is outside the portfolio."""
    text = content if isinstance(content, str) else content[0]["text"]
    result = json.loads(text)
    items = []
    for item in result["items"]:
        repository = item.get("full_name") or item.get("repository")
        if isinstance(repository, dict):
            repository = repository.get("full_name")
        if _is_allowed(str(repository)):
            items.append(item)
    return {**result, "items": items}


async def _search(tool: BaseTool, calls: list[dict[str, Any]]) -> str:
    """Run the searches at the same time and use those that worked."""

    async def search_one(arguments: dict[str, Any]) -> dict[str, Any]:
        content = await _call(tool, arguments)
        try:
            return _read_results(content)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise ToolException(_UNREADABLE) from exc

    outcomes = await asyncio.gather(*map(search_one, calls), return_exceptions=True)
    results = [outcome for outcome in outcomes if isinstance(outcome, dict)]
    errors = [outcome for outcome in outcomes if not isinstance(outcome, dict)]
    for error in errors:
        logger.warning("A GitHub search with %s failed: %s", tool.name, error)
    if not results:
        raise errors[0]
    items = [item for result in results for item in result["items"]]
    return json.dumps(
        {
            "total_count": sum(result.get("total_count", 0) for result in results),
            "incomplete_results": bool(errors)
            or any(result.get("incomplete_results") for result in results),
            "items": items,
        },
        ensure_ascii=False,
    )


def restrict_tool(tool: BaseTool) -> BaseTool:
    async def invoke(**arguments: Any) -> Any:
        calls = restrict_arguments(tool, arguments)
        if tool.name in _SEARCH_TOOLS:
            return await _search(tool, calls)
        return await _call(tool, calls[0])

    shared = ", ".join(f"{r.owner}/{r.name}" for r in config.SHARED_REPOSITORIES)
    note = (
        f"Only use this tool for GitHub user '{config.GITHUB_USERNAME}' and the "
        f"projects shared with a friend: {shared}."
    )
    if tool.name in _SEARCH_TOOLS:
        note += (
            " Without repo:owner/name in the query, all of them are searched. "
            "OR and NOT are not allowed."
        )
    elif shared:
        note += " Give the repository name; its owner is set for you."

    return StructuredTool(
        name=tool.name,
        description=f"{tool.description}\n{note}",
        args_schema=tool.args_schema,
        coroutine=invoke,
        handle_tool_error=True,
    )


async def get_github_tools() -> list[BaseTool] | None:
    """Return the tools, or None when GitHub is configured but cannot be reached.

    Only a successful result is kept. After a failure, questions go on without
    GitHub for a while instead of each waiting for it again.
    """
    global _cached_tools, _retry_at

    if not is_github_configured():
        return []
    if _cached_tools is not None:
        return _cached_tools

    async with _cache_lock:
        if _cached_tools is None and time.monotonic() >= _retry_at:
            try:
                async with asyncio.timeout(config.GITHUB_LOAD_TIMEOUT):
                    tools = await create_github_client().get_tools()
                _cached_tools = [
                    restrict_tool(tool) for tool in tools if tool.name in _ALLOWED_TOOLS
                ]
            except Exception:
                logger.exception("Could not load GitHub MCP tools")
                _retry_at = time.monotonic() + config.GITHUB_RETRY_DELAY

    return _cached_tools
