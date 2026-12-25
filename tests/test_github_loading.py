import asyncio
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.tools import ToolException
from mcp.types import CallToolResult, TextContent, Tool

from app.core import config
from app.sources import github

COMMITS = Tool(
    name="list_commits",
    inputSchema={"type": "object", "properties": {"owner": {}, "repo": {}}},
)
MERGE = Tool(name="merge_pull_request", inputSchema={"type": "object"})


async def hang() -> None:
    await asyncio.sleep(10)


class ConnectionCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.now = 1_000.0
        self.opened = 0
        self.closed = 0
        self.broken = asyncio.Event()
        self.list_tools = AsyncMock(return_value=SimpleNamespace(tools=[COMMITS]))
        self.call_tool = AsyncMock(
            return_value=CallToolResult(content=[TextContent(type="text", text="ok")])
        )
        clock = SimpleNamespace(monotonic=lambda: self.now)
        patches = [
            patch.object(github, "time", clock),
            patch.object(github, "_cached_tools", None),
            patch.object(github, "_cache_lock", asyncio.Lock()),
            patch.object(github, "_retry_at", 0.0),
            patch.object(github, "is_github_configured", return_value=True),
            patch.object(
                github, "create_github_client", return_value=Mock(session=self.session)
            ),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    @asynccontextmanager
    async def session(self, _name: str):
        self.opened += 1
        try:
            async with asyncio.TaskGroup() as group:

                async def fail_the_session() -> None:
                    await self.broken.wait()
                    raise RuntimeError("502")

                watcher = group.create_task(fail_the_session())
                yield SimpleNamespace(
                    list_tools=self.list_tools, call_tool=self.call_tool
                )
                watcher.cancel()
        finally:
            self.closed += 1

    async def load(self) -> list[str] | None:
        """Load the tools for one question and return their names."""
        async with github.GitHubConnection() as connection:
            tools = await github.get_github_tools(connection)
            return None if tools is None else [tool.name for tool in tools]


class GitHubLoadingTests(ConnectionCase):
    async def test_failure_is_retried_after_thirty_seconds(self) -> None:
        works = self.list_tools.return_value
        self.list_tools.side_effect = [RuntimeError("down"), works, works]

        with self.assertLogs("app.sources.github", "ERROR"):
            self.assertIsNone(await self.load())
        self.now += 29
        self.assertIsNone(await self.load())
        self.assertEqual(self.opened, 1)

        self.now += 1
        self.assertEqual(await self.load(), ["list_commits"])
        self.assertEqual(self.opened, 2)

    async def test_parallel_questions_cause_one_attempt(self) -> None:
        async def fail() -> None:
            await asyncio.sleep(0.01)
            raise RuntimeError("down")

        self.list_tools.side_effect = fail

        with self.assertLogs("app.sources.github", "ERROR"):
            await asyncio.gather(*(self.load() for _ in range(3)))

        self.assertEqual(self.opened, 1)

    async def test_slow_loading_is_given_up(self) -> None:
        self.list_tools.side_effect = hang

        with (
            patch.object(config, "GITHUB_LOAD_TIMEOUT", 0.05),
            self.assertLogs("app.sources.github", "ERROR"),
        ):
            tools = await asyncio.wait_for(self.load(), timeout=2)

        self.assertIsNone(tools)
        self.assertEqual(self.closed, 1)

    async def test_only_listed_tools_are_offered(self) -> None:
        self.list_tools.return_value = SimpleNamespace(tools=[MERGE, COMMITS])

        self.assertEqual(await self.load(), ["list_commits"])


class GitHubConnectionTests(ConnectionCase):
    async def test_all_lookups_of_a_question_share_a_connection(self) -> None:
        async with github.GitHubConnection() as connection:
            [tool] = await github.get_github_tools(connection)
            await asyncio.gather(*(tool.ainvoke({"repo": "a"}) for _ in range(3)))
            await tool.ainvoke({"repo": "GreenWave", "owner": "someone"})
            self.assertEqual((self.opened, self.closed), (1, 0))

        self.assertEqual((self.opened, self.closed), (1, 1))
        self.assertEqual(
            self.call_tool.await_args.args,
            ("list_commits", {"repo": "GreenWave", "owner": "eigen-devs"}),
        )

    async def test_every_question_gets_its_own_connection(self) -> None:
        for _ in range(2):
            async with github.GitHubConnection() as connection:
                await connection.list_tools()

        self.assertEqual((self.opened, self.closed), (2, 2))

    async def test_known_tools_do_not_wait_for_the_connection(self) -> None:
        await self.load()
        self.list_tools.side_effect = hang

        self.assertEqual(
            await asyncio.wait_for(self.load(), timeout=1), ["list_commits"]
        )
        self.assertEqual(self.closed, self.opened)

    async def test_lookup_fails_politely_when_the_connection_does(self) -> None:
        await self.load()
        self.list_tools.side_effect = RuntimeError("secret")

        async with github.GitHubConnection() as connection:
            [tool] = await github.get_github_tools(connection)
            with self.assertLogs("app.sources.github", "WARNING"):
                message = await tool.ainvoke(
                    {"type": "tool_call", "id": "1", "name": "t", "args": {"repo": "a"}}
                )

        self.assertEqual(message.status, "error")
        self.assertNotIn("secret", message.content)

    async def test_one_slow_lookup_leaves_the_connection_to_the_others(self) -> None:
        async with github.GitHubConnection() as connection:
            with self.assertRaises(TimeoutError):
                async with asyncio.timeout(0):
                    await connection.list_tools()

            self.assertEqual(await connection.list_tools(), [COMMITS])

    async def test_broken_connection_ends_its_calls_and_is_opened_again(self) -> None:
        answer = self.call_tool.return_value

        async def never(*_, **__) -> None:
            self.broken.set()
            await asyncio.sleep(10)

        self.call_tool.side_effect = never
        async with github.GitHubConnection() as connection:
            with self.assertLogs("app.sources.github", "WARNING"):
                results = await asyncio.wait_for(
                    asyncio.gather(
                        *(connection.call_tool("list_commits", {}) for _ in range(2)),
                        return_exceptions=True,
                    ),
                    timeout=1,
                )
            self.assertEqual([type(r) for r in results], [ConnectionError] * 2)

            self.broken = asyncio.Event()
            self.call_tool.side_effect = None
            self.assertIs(await connection.call_tool("list_commits", {}), answer)

        self.assertEqual((self.opened, self.closed), (2, 2))

    async def test_cancelled_question_closes_the_connection(self) -> None:
        reading = asyncio.Event()

        async def ask() -> None:
            async with github.GitHubConnection() as connection:
                await connection.list_tools()
                reading.set()
                await asyncio.sleep(10)

        task = asyncio.create_task(ask())
        await reading.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

        self.assertEqual((self.opened, self.closed), (1, 1))

    async def test_nothing_is_opened_when_no_tool_is_needed(self) -> None:
        async with github.GitHubConnection():
            pass

        self.assertEqual(self.opened, 0)

    async def test_refused_arguments_never_reach_github(self) -> None:
        async with github.GitHubConnection() as connection:
            [tool] = await github.get_github_tools(connection)
            tool.handle_tool_error = False
            with self.assertRaises(ToolException):
                await tool.ainvoke({"repo": "eigen-devs/NameThatLLM"})

        self.call_tool.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
