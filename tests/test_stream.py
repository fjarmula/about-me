import asyncio
import json
import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import StructuredTool

from app.assistant.types import (
    AgentConfigurationError,
    GroundedAnswer,
    RouteDecision,
)
from app.main import app
from app.sources.types import SourceEvent

QUOTA_DETAIL = (
    "The assistant has reached its current usage limit. Please try again later."
)
UNAVAILABLE_DETAIL = "The assistant is temporarily unavailable. Please try again."
BODY = {"message": "Hello", "history": []}


class FakeChatModel(GenericFakeChatModel):
    """Plays scripted tool calls and never contacts a provider."""

    answer: GroundedAnswer

    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        return RunnableLambda(lambda _: self.answer)


def tool_calls(*names: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {"name": name, "args": {}, "id": f"{name}-{index}"}
            for index, name in enumerate(names)
        ],
    )


def fake_model(answer: GroundedAnswer, *turns: AIMessage) -> FakeChatModel:
    final = AIMessage(
        content="",
        tool_calls=[
            {"name": "GroundedAnswer", "args": answer.model_dump(), "id": "answer"}
        ],
    )
    return FakeChatModel(messages=iter([*turns, final]), answer=answer)


def fake_tool(name: str = "list_commits", error: Exception | None = None):
    async def invoke() -> str:
        await asyncio.sleep(0)
        if error:
            raise error
        return "result"

    return StructuredTool.from_function(coroutine=invoke, name=name, description=name)


def answer(documents: bool = False, github: bool = False) -> GroundedAnswer:
    return GroundedAnswer(reply="**Hi**", used_documents=documents, used_github=github)


def source(kind: str, state: str) -> dict[str, str]:
    return {"type": "source", "kind": kind, "state": state}


def route(name: str) -> dict[str, str]:
    return {"type": "route", "route": name}


def final(*sources: tuple[str, str]) -> dict:
    return {
        "type": "answer",
        "reply": "**Hi**",
        "reply_html": "<p><strong>Hi</strong></p>\n",
        "sources": [{"kind": kind, "label": label} for kind, label in sources],
    }


DOCUMENTS = ("documents", "Vector DB")
GITHUB = ("github", "GitHub search")


class StreamEndpointTests(unittest.TestCase):
    def ask(
        self,
        route_name: str = "general",
        model: FakeChatModel | None = None,
        tools: list | None = None,
        path: str = "/chat/stream",
        **overrides,
    ):
        patches = {
            "get_model": Mock(return_value=model or fake_model(answer())),
            "get_router_model": Mock(),
            "classify_question": AsyncMock(
                return_value=RouteDecision(route=route_name)
            ),
            "is_vector_db_configured": Mock(return_value=True),
            "retrieve_context": Mock(return_value=[Document(page_content="CV")]),
            "get_github_tools": AsyncMock(return_value=tools or []),
            "read_projects": AsyncMock(return_value=""),
            **overrides,
        }
        documents = {
            name: patches.pop(name)
            for name in ("is_vector_db_configured", "retrieve_context")
        }
        with (
            patch.multiple("app.assistant.agent", **patches),
            patch.multiple("app.sources.documents", **documents),
            TestClient(app) as client,
        ):
            return client.post(path, json=BODY)

    def events(self, *args, **kwargs) -> list[dict]:
        response = self.ask(*args, **kwargs)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.text.endswith("\n"))
        return [json.loads(line) for line in response.text.splitlines()]

    def test_response_is_marked_as_unbuffered_ndjson(self) -> None:
        headers = self.ask().headers

        self.assertEqual(headers["content-type"], "application/x-ndjson")
        self.assertIn("no-transform", headers["cache-control"])
        self.assertEqual(headers["x-accel-buffering"], "no")
        self.assertNotIn("content-length", headers)

    def test_general_route_reads_no_source(self) -> None:
        self.assertEqual(self.events("general"), [route("general"), final()])

    def test_profile_route_reports_documents(self) -> None:
        self.assertEqual(
            self.events("profile", fake_model(answer(documents=True))),
            [
                route("profile"),
                source("documents", "reading"),
                source("documents", "done"),
                final(DOCUMENTS),
            ],
        )

    def test_github_route_reports_each_period_of_reading(self) -> None:
        model = fake_model(
            answer(github=True),
            tool_calls("list_commits", "search_code"),
            tool_calls("list_commits"),
        )

        self.assertEqual(
            self.events("github", model, [fake_tool(), fake_tool("search_code")]),
            [
                route("github"),
                source("github", "reading"),
                source("github", "done"),
                source("github", "reading"),
                source("github", "done"),
                final(GITHUB),
            ],
        )

    def test_combined_route_reads_documents_before_github(self) -> None:
        model = fake_model(
            answer(documents=True, github=True), tool_calls("list_commits")
        )

        self.assertEqual(
            self.events("combined", model, [fake_tool()]),
            [
                route("combined"),
                source("documents", "reading"),
                source("documents", "done"),
                source("github", "reading"),
                source("github", "done"),
                final(DOCUMENTS, GITHUB),
            ],
        )

    def test_github_is_not_reported_when_no_tool_is_called(self) -> None:
        self.assertEqual(
            self.events("github", fake_model(answer()), [fake_tool()]),
            [route("github"), final()],
        )

    def test_overview_alone_is_reported_and_named_as_a_source(self) -> None:
        async def read(question, earlier, report):
            report(SourceEvent(kind="github", state="reading"))
            await asyncio.sleep(0)
            report(SourceEvent(kind="github", state="done"))
            return "## fjarmula/about-me"

        for tools in ([], [fake_tool()]):
            with self.subTest(tools=len(tools)):
                self.assertEqual(
                    self.events(
                        "github",
                        fake_model(answer(github=True)),
                        tools,
                        read_projects=read,
                    ),
                    [
                        route("github"),
                        source("github", "reading"),
                        source("github", "done"),
                        final(GITHUB),
                    ],
                )

    def test_github_is_no_source_when_nothing_was_read(self) -> None:
        for overview in ("", None):
            with self.subTest(overview=overview):
                events = self.events(
                    "github",
                    fake_model(answer(github=True)),
                    [fake_tool()],
                    read_projects=AsyncMock(return_value=overview),
                )
                self.assertEqual(events, [route("github"), final()])

    def test_unavailable_sources_are_not_reported(self) -> None:
        self.assertEqual(
            self.events("combined", is_vector_db_configured=Mock(return_value=False)),
            [route("combined"), final()],
        )

    def test_failed_retrieval_ends_reading_without_a_source(self) -> None:
        with self.assertLogs("app.sources.documents", "ERROR"):
            events = self.events(
                "profile",
                fake_model(answer(documents=True)),
                retrieve_context=Mock(side_effect=RuntimeError("secret")),
            )

        self.assertEqual(
            events,
            [
                route("profile"),
                source("documents", "reading"),
                source("documents", "done"),
                final(),
            ],
        )

    def test_errors_match_the_chat_endpoint(self) -> None:
        cases = [
            (AgentConfigurationError("Not configured."), 503, "Not configured."),
            (RuntimeError("429 RESOURCE_EXHAUSTED: secret"), 429, QUOTA_DETAIL),
            (RuntimeError("secret"), 502, UNAVAILABLE_DETAIL),
        ]
        for error, status, detail in cases:
            with self.subTest(status=status):
                failing = {"get_model": Mock(side_effect=error)}
                if status != 503:
                    with self.assertLogs("app.api.chat"):
                        events = self.events(**failing)
                        response = self.ask(path="/chat", **failing)
                else:
                    events = self.events(**failing)
                    response = self.ask(path="/chat", **failing)

                self.assertEqual(
                    events, [{"type": "error", "status": status, "detail": detail}]
                )
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json(), {"detail": detail})

    def test_chat_returns_the_streamed_answer(self) -> None:
        response = self.ask("profile", fake_model(answer(documents=True)), path="/chat")

        expected = final(DOCUMENTS)
        del expected["type"]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected)

    def test_invalid_request_is_rejected_before_streaming(self) -> None:
        with TestClient(app) as client:
            response = client.post("/chat/stream", json={"message": ""})

        self.assertEqual(response.status_code, 422)


class DisconnectTests(unittest.IsolatedAsyncioTestCase):
    async def test_steps_arrive_early_and_work_stops_on_disconnect(self) -> None:
        route_received = asyncio.Event()
        answering = asyncio.Event()
        cancelled = asyncio.Event()
        sent = b""

        async def never_answers(*_) -> None:
            answering.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise

        requests = [{"type": "http.request", "body": json.dumps(BODY).encode()}]

        async def receive() -> dict:
            if requests:
                return requests.pop()
            await route_received.wait()
            await answering.wait()
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            nonlocal sent
            sent += message.get("body", b"")
            if sent:
                route_received.set()

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "path": "/chat/stream",
            "raw_path": b"/chat/stream",
            "query_string": b"",
            "root_path": "",
            "scheme": "http",
            "headers": [(b"content-type", b"application/json")],
        }
        with (
            patch("app.assistant.agent.get_model"),
            patch("app.assistant.agent.get_router_model"),
            patch(
                "app.assistant.agent.classify_question",
                new=AsyncMock(return_value=RouteDecision(route="general")),
            ),
            patch("app.assistant.agent.answer_without_github", new=never_answers),
        ):
            await asyncio.wait_for(app(scope, receive, send), timeout=5)
            await asyncio.wait_for(cancelled.wait(), timeout=5)

        self.assertEqual(json.loads(sent), route("general"))


if __name__ == "__main__":
    unittest.main()
