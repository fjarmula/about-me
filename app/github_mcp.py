import asyncio
import logging

from langchain_core.tools import BaseTool
from langchain_mcp_adapters.client import MultiServerMCPClient

from app.core.config import settings

logger = logging.getLogger(__name__)
_tools: list[BaseTool] | None = None
_tools_lock = asyncio.Lock()


def is_github_configured() -> bool:
    return bool(settings.GITHUB_PERSONAL_ACCESS_TOKEN and settings.GITHUB_USERNAME)


async def get_github_tools() -> list[BaseTool]:
    global _tools

    if not is_github_configured():
        return []
    if _tools is not None:
        return _tools

    async with _tools_lock:
        if _tools is not None:
            return _tools

        client = MultiServerMCPClient(
            {
                "github": {
                    "transport": "streamable_http",
                    "url": settings.GITHUB_MCP_URL,
                    "headers": {
                        "Authorization": f"Bearer {settings.GITHUB_PERSONAL_ACCESS_TOKEN}",
                        "X-MCP-Toolsets": "repos",
                        "X-MCP-Readonly": "true",
                    },
                }
            }
        )
        try:
            _tools = await client.get_tools()
        except Exception:
            logger.exception("Could not load GitHub MCP tools")
            _tools = []

    return _tools
