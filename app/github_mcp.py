import asyncio
import logging

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.core import config

logger = logging.getLogger(__name__)
_cached_tools: list[BaseTool] | None = None
_cache_lock = asyncio.Lock()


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


async def get_github_tools() -> list[BaseTool]:
    global _cached_tools

    if not is_github_configured():
        return []
    if _cached_tools is not None:
        return _cached_tools

    async with _cache_lock:
        if _cached_tools is None:
            try:
                _cached_tools = await create_github_client().get_tools()
            except Exception:
                logger.exception("Could not load GitHub MCP tools")
                _cached_tools = []

    return _cached_tools or []
