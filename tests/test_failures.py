"""Long chats, time limits and unavailable sources, with fakes for every service."""

import asyncio
import json
import threading
import unittest
from types import MappingProxyType
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.messages import convert_to_messages
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import StructuredTool

from app.assistant import agent
from app.assistant.types import RouteDecision
from app.core import config
from app.main import app
from app.sources import documents as document_source
from app.sources import github
from tests.test_stream import (
    DOCUMENTS,
    GITHUB,
    QUOTA_DETAIL,
    UNAVAILABLE_DETAIL,
    FakeChatModel,
    answer,
    fake_tool,
    final,
    route,
    source,
    tool_calls,
)

TIMEOUT_DETAIL = "The assistant took too long to answer. Please try again."
NOT_FOUND_HINT = "do not say that the information does not exist"
PATHS = ("/chat", "/chat/stream")


class RecordingModel(FakeChatModel):
    """Keeps every list of messages that would have gone to the provider."""

    seen: list

    def _generate(self, messages, *args, **kwargs):
        self.seen.append(messages)
        return super()._generate(messages, *args, **kwargs)

    def with_structured_output(self, schema, **kwargs):
        def reply(messages):
            self.seen.append(messages)
            return self.answer

        return RunnableLambda(reply)


def model(grounded=None, *turns) -> RecordingModel:
    grounded = grounded or answer()
    last = tool_calls("GroundedAnswer")
    last.tool_calls[0]["args"] = grounded.model_dump()
    return RecordingModel(messages=iter([*turns, last]), answer=grounded, seen=[])


async def hang(*_, **__):
    """Longer than any limit set here, but not forever if a limit is missing."""
    await asyncio.sleep(3)
    return "too late"


def hanging_tool() -> StructuredTool:
    return StructuredTool.from_function(
        coroutine=hang, name="list_commits", description="list_commits"
    )


class FailureCase(unittest.TestCase):
    def ask(
        self,
        path="/chat/stream",
        route_name="combined",
        chat_model=None,
        tools=None,
        body=None,
        retrieve=None,
        router=None,
        limits=None,
        projects="",
    ):
        self.model = chat_model or model()
        replaced = {
            "get_model": Mock(return_value=self.model),
            "get_router_model": Mock(),
            "classify_question": router
            or AsyncMock(return_value=RouteDecision(route=route_name)),
            "read_projects": AsyncMock(return_value=projects),
        }
        if tools is not None:
            replaced["get_github_tools"] = AsyncMock(return_value=tools)
        with (
            patch.multiple(agent, **replaced),
            patch.object(document_source, "is_vector_db_configured", lambda: True),
            patch.object(
                document_source,
                "retrieve_context",
                retrieve or Mock(return_value=[Document(page_content="CV")]),
            ),
            patch.multiple(config, create=True, NO_LIMIT=None, **(limits or {})),
            TestClient(app) as client,
        ):
            return client.post(path, json=body or {"message": "Hello", "history": []})

    def events(self, **kwargs) -> list[dict]:
        response = self.ask(**kwargs)
        self.assertEqual(response.status_code, 200, response.text)
        return [json.loads(line) for line in response.text.splitlines()]

    def sent(self, kind: str) -> list[str]:
        """Texts of one kind among the messages that the answering model got."""
        return [
            message.content
            for message in convert_to_messages(self.model.seen[0])
            if message.type == kind
        ]

    def prompt(self) -> str:
        return self.sent("human")[-1]


class LongHistoryTests(FailureCase):
    def body(self, content_length: int, message_length: int = 5) -> dict:
        return {
            "message": "q" * message_length,
            "history": [{"role": "assistant", "content": "a" * content_length}],
        }

    def test_long_answers_are_accepted_and_shortened(self) -> None:
        for path in PATHS:
            with self.subTest(path=path):
                response = self.ask(
                    path=path, route_name="general", body=self.body(20_000)
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.sent("ai"), ["a" * 4_000])

    def test_limits_of_history_and_message(self) -> None:
        for path in PATHS:
            for body in (self.body(20_001), self.body(10, message_length=4_001)):
                with self.subTest(path=path):
                    self.assertEqual(self.ask(path=path, body=body).status_code, 422)


class RouterTests(FailureCase):
    def assert_combined(self, router, limits=None) -> None:
        with self.assertLogs("app.assistant.agent", "ERROR"):
            events = self.events(router=router, limits=limits, tools=[])

        self.assertEqual(events[0], route("combined"))
        self.assertEqual(events[-1]["type"], "answer")

    def test_failed_router_uses_both_sources(self) -> None:
        self.assert_combined(AsyncMock(side_effect=RuntimeError("secret")))

    def test_router_without_a_decision_uses_both_sources(self) -> None:
        self.assert_combined(AsyncMock(return_value=None))

    def test_slow_router_uses_both_sources(self) -> None:
        self.assert_combined(hang, {"ROUTER_TIMEOUT": 0.05, "ANSWER_TIMEOUT": 2})

    def test_quota_error_of_the_router_is_still_429(self) -> None:
        router = AsyncMock(side_effect=RuntimeError("429 RESOURCE_EXHAUSTED"))
        with self.assertLogs("app.api.chat", "WARNING"):
            response = self.ask(path="/chat", router=router)

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json(), {"detail": QUOTA_DETAIL})


class UnavailableSourceTests(FailureCase):
    def test_slow_documents_leave_the_answer_to_github(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)

        def slow(*_):
            release.wait(2)
            raise RuntimeError("too late")

        with self.assertLogs("app.sources.documents", "ERROR"):
            events = self.events(
                chat_model=model(answer(documents=True, github=True)),
                tools=[fake_tool()],
                retrieve=slow,
                limits={"DOCUMENTS_TIMEOUT": 0.05},
            )

        self.assertEqual(
            events[1:3],
            [source("documents", "reading"), source("documents", "done")],
        )
        self.assertEqual(events[-1], final())
        self.assertIn("documents could not be read just now", self.prompt())
        self.assertIn(NOT_FOUND_HINT, self.prompt())

    def test_model_is_told_that_documents_failed(self) -> None:
        with self.assertLogs("app.sources.documents", "ERROR"):
            self.events(
                route_name="profile",
                retrieve=Mock(side_effect=RuntimeError("secret")),
            )

        self.assertIn("documents could not be read just now", self.prompt())
        self.assertIn(NOT_FOUND_HINT, self.prompt())

    def events_without_tools(self, **kwargs) -> list[dict]:
        client = Mock(session=Mock(side_effect=RuntimeError("secret")))
        with (
            patch.object(github, "_cached_tools", None),
            patch.object(github, "_cache_lock", asyncio.Lock()),
            patch.object(github, "_retry_at", 0.0),
            patch.object(github, "is_github_configured", return_value=True),
            patch.object(github, "create_github_client", return_value=client),
            self.assertLogs("app.sources.github", "ERROR"),
        ):
            return self.events(**kwargs)

    def test_model_is_told_that_github_could_not_be_loaded(self) -> None:
        events = self.events_without_tools(projects=None)

        self.assertEqual(events[-1]["type"], "answer")
        self.assertIn("GitHub could not be read just now", self.prompt())
        self.assertIn("Document context:\n", self.prompt())

    def test_overview_is_used_when_the_tools_could_not_be_loaded(self) -> None:
        events = self.events_without_tools(
            projects="## fjarmula/about-me", chat_model=model(answer(github=True))
        )

        self.assertEqual(events[-1], final(GITHUB))
        self.assertIn("## fjarmula/about-me", self.prompt())
        self.assertIn("The rest of GitHub (code, files", self.prompt())

    def test_nothing_is_added_when_every_source_was_read(self) -> None:
        self.events(tools=[])

        self.assertNotIn("could not be read", self.prompt())

    def restricted(self, tool) -> list:
        with patch.object(config, "GITHUB_USERNAME", "someone"):
            return [github.restrict_tool(tool)]

    def assert_answer_without_github(self, tool, limits=None) -> None:
        with self.assertLogs("app.sources.github", "WARNING"):
            events = self.events(
                chat_model=model(
                    answer(documents=True, github=True), tool_calls("list_commits")
                ),
                tools=self.restricted(tool),
                limits=limits,
            )

        self.assertEqual(
            events[3:],
            [
                source("github", "reading"),
                source("github", "done"),
                final(DOCUMENTS),
            ],
        )
        result = self.model.seen[-1][-1]
        self.assertEqual(result.type, "tool")
        self.assertIn(NOT_FOUND_HINT, result.content)

    def test_failed_tool_call_does_not_end_the_answer(self) -> None:
        self.assert_answer_without_github(fake_tool(error=RuntimeError("secret")))

    def test_slow_tool_call_does_not_end_the_answer(self) -> None:
        self.assert_answer_without_github(
            hanging_tool(), {"GITHUB_CALL_TIMEOUT": 0.05, "ANSWER_TIMEOUT": 2}
        )

    def test_successful_tool_call_is_named_as_a_source(self) -> None:
        events = self.events(
            route_name="github",
            chat_model=model(answer(github=True), tool_calls("list_commits")),
            tools=self.restricted(fake_tool()),
        )

        self.assertEqual(events[-1], final(GITHUB))


class AnswerTimeoutTests(FailureCase):
    LIMITS = MappingProxyType({"ANSWER_TIMEOUT": 0.2})

    def test_slow_answer_is_504_on_both_endpoints(self) -> None:
        for path in PATHS:
            with (
                self.subTest(path=path),
                patch.object(agent, "answer_without_github", new=self.slow),
                self.assertLogs("app.api.chat"),
            ):
                response = self.ask(path=path, tools=[], limits=self.LIMITS)

            if path == "/chat":
                self.assertEqual(response.status_code, 504)
                self.assertEqual(response.json(), {"detail": TIMEOUT_DETAIL})
            else:
                self.assertEqual(
                    json.loads(response.text.splitlines()[-1]),
                    {"type": "error", "status": 504, "detail": TIMEOUT_DETAIL},
                )

    @staticmethod
    async def slow(*_):
        await asyncio.sleep(2)
        return answer()

    def test_reading_ends_when_time_runs_out(self) -> None:
        with self.assertLogs("app.api.chat"):
            events = self.events(
                route_name="github",
                chat_model=model(answer(), tool_calls("list_commits")),
                tools=[hanging_tool()],
                limits=self.LIMITS,
            )

        self.assertEqual(
            events[1:],
            [
                source("github", "reading"),
                source("github", "done"),
                {"type": "error", "status": 504, "detail": TIMEOUT_DETAIL},
            ],
        )

    def test_timeout_inside_the_model_is_not_a_slow_answer(self) -> None:
        failing = AsyncMock(side_effect=TimeoutError())
        with (
            patch.object(agent, "answer_without_github", new=failing),
            self.assertLogs("app.api.chat"),
        ):
            response = self.ask(path="/chat", tools=[])

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json(), {"detail": UNAVAILABLE_DETAIL})


class CancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_request_stays_cancelled(self) -> None:
        with (
            patch.object(agent, "get_model"),
            patch.object(agent, "get_router_model"),
            patch.object(agent, "classify_question", new=hang),
        ):
            task = asyncio.create_task(agent.run_agent("Hello"))
            await asyncio.sleep(0.01)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task


if __name__ == "__main__":
    unittest.main()
