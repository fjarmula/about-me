import asyncio
import logging
import re
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool, ToolException
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.core import config

logger = logging.getLogger(__name__)
_cached_tools: list[BaseTool] | None = None
_cache_lock = asyncio.Lock()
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
_OWNER_QUALIFIER = re.compile(r"\b(?:org|user):([^\s]+)", re.IGNORECASE)
_REPO_QUALIFIER = re.compile(r"\brepo:([^/\s]+)/", re.IGNORECASE)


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


def restrict_arguments(tool: BaseTool, arguments: dict[str, Any]) -> dict[str, Any]:
    restricted = dict(arguments)
    schema = tool.args_schema
    properties = (
        schema.get("properties", {})
        if isinstance(schema, dict)
        else schema.model_json_schema().get("properties", {})
    )

    if "owner" in properties:
        restricted["owner"] = config.GITHUB_USERNAME
    if "repo" in restricted and "/" in str(restricted["repo"]):
        raise ToolException("Repository names must not include an owner.")

    if tool.name in {"search_code", "search_repositories"}:
        query = str(restricted.get("query", ""))
        owners = _OWNER_QUALIFIER.findall(query) + _REPO_QUALIFIER.findall(query)
        if any(owner.lower() != config.GITHUB_USERNAME.lower() for owner in owners):
            raise ToolException("GitHub searches are limited to the portfolio owner.")
        if re.search(r"\bOR\b", query, re.IGNORECASE):
            raise ToolException("OR queries are not allowed in portfolio searches.")
        restricted["query"] = f"{query} user:{config.GITHUB_USERNAME}".strip()

    return restricted


def restrict_tool(tool: BaseTool) -> BaseTool:
    async def invoke(**arguments: Any) -> Any:
        return await tool.ainvoke(restrict_arguments(tool, arguments))

    return StructuredTool(
        name=tool.name,
        description=(
            f"{tool.description}\nOnly use this tool for GitHub user "
            f"'{config.GITHUB_USERNAME}'."
        ),
        args_schema=tool.args_schema,
        coroutine=invoke,
        handle_tool_error=True,
    )


async def get_github_tools() -> list[BaseTool]:
    global _cached_tools

    if not is_github_configured():
        return []
    if _cached_tools is not None:
        return _cached_tools

    async with _cache_lock:
        if _cached_tools is None:
            try:
                tools = await create_github_client().get_tools()
                _cached_tools = [
                    restrict_tool(tool) for tool in tools if tool.name in _ALLOWED_TOOLS
                ]
            except Exception:
                logger.exception("Could not load GitHub MCP tools")
                _cached_tools = []

    return _cached_tools or []
