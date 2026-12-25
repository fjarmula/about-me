import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.core import config
from app.sources import github


class GitHubLoadingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.now = 1_000.0
        self.get_tools = AsyncMock(return_value=[])
        clock = SimpleNamespace(monotonic=lambda: self.now)
        patches = [
            patch.object(github, "time", clock, create=True),
            patch.object(github, "_cached_tools", None),
            patch.object(github, "_cache_lock", asyncio.Lock()),
            patch.object(github, "_retry_at", 0.0, create=True),
            patch.object(github, "is_github_configured", return_value=True),
            patch.object(
                github,
                "create_github_client",
                return_value=Mock(get_tools=self.get_tools),
            ),
            patch.object(github, "restrict_tool", new=lambda tool: tool),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    async def test_failure_is_retried_after_thirty_seconds(self) -> None:
        tool = SimpleNamespace(name="list_commits")
        self.get_tools.side_effect = [RuntimeError("down"), [tool]]

        with self.assertLogs("app.sources.github", "ERROR"):
            self.assertFalse(await github.get_github_tools())
        self.now += 29
        self.assertFalse(await github.get_github_tools())
        self.assertEqual(self.get_tools.await_count, 1)

        self.now += 1
        self.assertEqual(await github.get_github_tools(), [tool])
        self.assertEqual(await github.get_github_tools(), [tool])
        self.assertEqual(self.get_tools.await_count, 2)

    async def test_parallel_questions_cause_one_attempt(self) -> None:
        async def fail() -> list:
            await asyncio.sleep(0.01)
            raise RuntimeError("down")

        self.get_tools.side_effect = fail

        with self.assertLogs("app.sources.github", "ERROR"):
            await asyncio.gather(*(github.get_github_tools() for _ in range(3)))

        self.assertEqual(self.get_tools.await_count, 1)

    async def test_slow_loading_is_given_up(self) -> None:
        async def never() -> list:
            await asyncio.sleep(10)
            return []

        self.get_tools.side_effect = never

        with (
            patch.object(config, "GITHUB_LOAD_TIMEOUT", 0.05, create=True),
            self.assertLogs("app.sources.github", "ERROR"),
        ):
            tools = await asyncio.wait_for(github.get_github_tools(), timeout=2)

        self.assertIsNone(tools)


if __name__ == "__main__":
    unittest.main()
