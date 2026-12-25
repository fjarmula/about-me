"""Which repositories the assistant can reach, whatever the model asks for."""

import asyncio
import json
import unittest
from unittest.mock import patch

from langchain_core.tools import StructuredTool, ToolException

from app.core import config
from app.sources import github

REPOSITORY_TOOLS = sorted(
    github._ALLOWED_TOOLS - {"search_code", "search_repositories"}
)
SEARCH_TOOLS = ("search_code", "search_repositories")
OWN = "user:fjarmula"
GREENWAVE = "repo:eigen-devs/GreenWave"
BIRDCLEF = "repo:eigen-devs/BirdCLEF2026"


def make_tool(name: str, coroutine=None) -> StructuredTool:
    fields = (
        ["query"] if name in SEARCH_TOOLS else ["owner", "repo", "path", "sha", "ref"]
    )

    async def nothing(**_):
        return ""

    return StructuredTool(
        name=name,
        description=name,
        args_schema={
            "type": "object",
            "properties": {field: {"type": "string"} for field in [*fields, "tag"]},
        },
        coroutine=coroutine or nothing,
    )


def restrict(name: str, **arguments):
    return github.restrict_arguments(make_tool(name), arguments)


def queries(name: str, query: str) -> list[str]:
    return [item["query"] for item in restrict(name, query=query)]


def found(*repositories: str, key: str = "repository") -> list[dict]:
    items = [{key: repository} for repository in repositories]
    payload = {"total_count": len(items), "incomplete_results": False, "items": items}
    return [{"type": "text", "text": json.dumps(payload)}]


class SharedListTests(unittest.TestCase):
    def test_exactly_two_repositories_are_shared(self) -> None:
        self.assertEqual(
            [(item.owner, item.name) for item in config.SHARED_REPOSITORIES],
            [("eigen-devs", "GreenWave"), ("eigen-devs", "BirdCLEF2026")],
        )


class OwnerTests(unittest.TestCase):
    def test_shared_names_get_their_owner(self) -> None:
        for tool in REPOSITORY_TOOLS:
            for name in ("GreenWave", "greenwave", "BIRDCLEF2026", "BirdCLEF2026"):
                for owner in (None, "fjarmula", "someone", "NameThatLLM"):
                    with self.subTest(tool=tool, name=name, owner=owner):
                        extra = {} if owner is None else {"owner": owner}
                        [result] = restrict(tool, repo=name, **extra)

                        self.assertEqual(result["owner"], "eigen-devs")
                        self.assertEqual(result["repo"], name)

    def test_every_other_name_gets_the_portfolio_owner(self) -> None:
        names = ("about-me", "NameThatLLM", "GreenWave2", "Green", "BirdCLEF")
        for tool in REPOSITORY_TOOLS:
            for name in names:
                for owner in ("eigen-devs", "EIGEN-DEVS", "someone"):
                    with self.subTest(tool=tool, name=name, owner=owner):
                        [result] = restrict(tool, repo=name, owner=owner)

                        self.assertEqual(result["owner"], "fjarmula")

    def test_names_that_are_not_names_are_refused(self) -> None:
        names = (
            "eigen-devs/NameThatLLM",
            "GreenWave/../NameThatLLM",
            "..",
            ".",
            "GreenWave?x=1",
            "GreenWave#",
            "GreenWave%2F..",
            "repo:eigen-devs",
            "",
        )
        for tool in REPOSITORY_TOOLS:
            for name in names:
                with (
                    self.subTest(tool=tool, name=name),
                    self.assertRaises(ToolException),
                ):
                    restrict(tool, repo=name)

    def test_other_arguments_cannot_leave_the_repository(self) -> None:
        for field in ("path", "sha", "ref", "tag"):
            for value in ("../../NameThatLLM", "a/../../x", "%2e%2e/x", "a%2F..%2Fx"):
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaises(ToolException),
                ):
                    restrict("get_file_contents", repo="GreenWave", **{field: value})


class QueryTests(unittest.TestCase):
    def test_a_search_without_a_repository_covers_all_of_them(self) -> None:
        self.assertEqual(
            queries("search_code", "traffic"),
            [f"{OWN} traffic", f"{GREENWAVE} traffic", f"{BIRDCLEF} traffic"],
        )
        self.assertEqual(
            queries("search_repositories", "traffic"),
            [f"{OWN} {GREENWAVE} {BIRDCLEF} traffic"],
        )
        self.assertEqual(
            queries("search_code", "traffic user:FJarmula"),
            queries("search_code", "traffic"),
        )

    def test_a_named_repository_is_the_only_one_searched(self) -> None:
        for tool in SEARCH_TOOLS:
            for query in (
                "traffic repo:eigen-devs/GreenWave",
                "traffic REPO:Eigen-Devs/greenwave",
                "traffic repo:fjarmula/GreenWave",
            ):
                with self.subTest(tool=tool, query=query):
                    self.assertEqual(queries(tool, query), [f"{GREENWAVE} traffic"])
            with self.subTest(tool=tool):
                self.assertEqual(
                    queries(tool, "x repo:fjarmula/about-me"),
                    ["repo:fjarmula/about-me x"],
                )

    def test_named_repositories_are_searched_together_or_one_by_one(self) -> None:
        query = f"x repo:fjarmula/about-me {BIRDCLEF}"

        self.assertEqual(
            queries("search_code", query),
            ["repo:fjarmula/about-me x", f"{BIRDCLEF} x"],
        )
        self.assertEqual(
            queries("search_repositories", query),
            [f"repo:fjarmula/about-me {BIRDCLEF} x"],
        )

    def test_queries_that_reach_elsewhere_are_refused(self) -> None:
        refused = (
            "x repo:eigen-devs/NameThatLLM",
            "x REPO:EIGEN-DEVS/NAMETHATLLM",
            "x repo:someone/GreenWave",
            "x repo:NameThatLLM",
            "x repo:eigen-devs/GreenWave/extra",
            "x org:eigen-devs",
            "x Org:Eigen-Devs",
            "x user:eigen-devs",
            "x USER:someone",
            "x owner:x user:someone",
            'x user:"eigen-devs"',
            'x "user:eigen-devs"',
            'x "repo:eigen-devs/NameThatLLM"',
            '"a repo:eigen-devs/NameThatLLM b"',
            "x -repo:eigen-devs/GreenWave",
            "x -user:fjarmula",
            "x -org:eigen-devs",
            "x (repo:eigen-devs/NameThatLLM)",
            "x,repo:eigen-devs/NameThatLLM",
            "x OR y",
            "x or y",
            "NOT repo:eigen-devs/GreenWave",
            "x NOT",
            'x "unclosed',
            'x \\"y"',
        )
        for tool in SEARCH_TOOLS:
            for query in refused:
                with (
                    self.subTest(tool=tool, query=query),
                    self.assertRaises(ToolException),
                ):
                    restrict(tool, query=query)


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def run_search(self, coroutine, query="traffic", name="search_code"):
        tool = github.restrict_tool(make_tool(name, coroutine))
        call = {"type": "tool_call", "id": "1", "name": name, "args": {"query": query}}
        return await tool.ainvoke(call)

    async def test_results_are_put_together(self) -> None:
        running = []
        most = []

        async def search(query: str):
            running.append(query)
            await asyncio.sleep(0.01)
            most.append(len(running))
            running.remove(query)
            if query.startswith(OWN):
                return found("fjarmula/about-me")
            return found(query.split()[0].removeprefix("repo:"))

        message = await self.run_search(search)

        result = json.loads(message.content)
        self.assertEqual(max(most), 3)
        self.assertEqual(result["total_count"], 3)
        self.assertEqual(
            [item["repository"] for item in result["items"]],
            ["fjarmula/about-me", "eigen-devs/GreenWave", "eigen-devs/BirdCLEF2026"],
        )

    async def test_results_from_elsewhere_are_dropped(self) -> None:
        for name, key in (
            ("search_code", "repository"),
            ("search_repositories", "full_name"),
        ):

            async def search(query: str, key=key):
                return found(
                    "eigen-devs/NameThatLLM", "someone/x", "fjarmula/a", key=key
                )

            with self.subTest(name=name):
                message = await self.run_search(search, name=name)

                items = json.loads(message.content)["items"]
                self.assertEqual({item[key] for item in items}, {"fjarmula/a"})

    async def test_one_failed_or_slow_search_leaves_the_others(self) -> None:
        async def search(query: str):
            if query.startswith(GREENWAVE):
                raise ToolException("unable to parse query")
            if query.startswith(BIRDCLEF):
                await asyncio.sleep(3)
            return found("fjarmula/about-me")

        with (
            patch.object(config, "GITHUB_CALL_TIMEOUT", 0.05),
            self.assertLogs("app.sources.github", "WARNING"),
        ):
            message = await asyncio.wait_for(self.run_search(search), timeout=2)

        result = json.loads(message.content)
        self.assertEqual(message.status, "success")
        self.assertTrue(result["incomplete_results"])
        self.assertEqual(len(result["items"]), 1)

    async def test_an_error_returned_as_text_counts_as_failed(self) -> None:
        async def search(query: str):
            raise ToolException("unable to parse query")

        tool = make_tool("search_code", search)
        tool.handle_tool_error = True
        restricted = github.restrict_tool(tool)

        with self.assertLogs("app.sources.github", "WARNING"):
            message = await restricted.ainvoke(
                {"type": "tool_call", "id": "1", "name": "s", "args": {"query": "x"}}
            )

        self.assertEqual(message.status, "error")


class ErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_refused_read_is_an_error_without_links(self) -> None:
        async def refuse(**_):
            raise ToolException("GET https://api.github.com/x: 403 see https://a.b/1")

        tool = make_tool("get_file_contents", refuse)
        tool.handle_tool_error = True
        call = {"type": "tool_call", "id": "1", "name": "t", "args": {"repo": "a"}}

        message = await github.restrict_tool(tool).ainvoke(call)

        self.assertEqual(message.status, "error")
        self.assertIn("403", message.content)
        self.assertNotIn("http", message.content)


class DescriptionTests(unittest.TestCase):
    def test_tools_name_the_shared_repositories(self) -> None:
        for name in sorted(github._ALLOWED_TOOLS):
            description = github.restrict_tool(make_tool(name)).description
            with self.subTest(name=name):
                self.assertIn("eigen-devs/GreenWave", description)
                self.assertIn("eigen-devs/BirdCLEF2026", description)


if __name__ == "__main__":
    unittest.main()
