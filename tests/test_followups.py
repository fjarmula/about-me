import unittest
from unittest.mock import AsyncMock, patch

from langchain_core.documents import Document

from app.assistant.agent import choose_route, select_sources
from app.assistant.prompts import build_messages, format_context, get_system_prompt
from app.assistant.types import ChatMessage, RouteDecision
from app.sources.github import GitHubConnection


async def searched_for(decision: RouteDecision, message: str) -> str:
    with patch(
        "app.assistant.agent.read_documents", new=AsyncMock(return_value=[])
    ) as documents:
        await select_sources(decision, message, [], GitHubConnection())
    return documents.await_args.args[0]


class SearchQuestionTests(unittest.IsolatedAsyncioTestCase):
    async def test_notes_are_searched_with_the_complete_question(self) -> None:
        decision = RouteDecision(
            route="profile", search_query="When does Filip graduate?"
        )

        query = await searched_for(decision, "And when does he finish?")

        self.assertEqual(query, "When does Filip graduate?")

    async def test_empty_search_question_uses_the_message(self) -> None:
        for search_query in ("", "  "):
            decision = RouteDecision(route="profile", search_query=search_query)

            self.assertEqual(await searched_for(decision, "Kiedy?"), "Kiedy?")

    async def test_failed_router_searches_with_the_message(self) -> None:
        with (
            patch("app.assistant.agent.get_router_model"),
            patch(
                "app.assistant.agent.classify_question",
                new=AsyncMock(side_effect=TimeoutError),
            ),
            self.assertLogs("app.assistant.agent", "ERROR"),
        ):
            decision = await choose_route("And there?", [])

        with (
            patch(
                "app.assistant.agent.get_github_tools",
                new=AsyncMock(return_value=[]),
            ),
            patch("app.assistant.agent.read_projects", new=AsyncMock(return_value="")),
        ):
            query = await searched_for(decision, "And there?")

        self.assertEqual((decision.route, query), ("combined", "And there?"))

    async def test_projects_and_model_still_get_the_message(self) -> None:
        decision = RouteDecision(route="combined", search_query="Rewritten question")
        projects = AsyncMock(return_value="")
        with (
            patch(
                "app.assistant.agent.read_documents",
                new=AsyncMock(return_value=[]),
            ),
            patch("app.assistant.agent.read_projects", new=projects),
            patch(
                "app.assistant.agent.get_github_tools",
                new=AsyncMock(return_value=[]),
            ),
        ):
            await select_sources(decision, "Co to?", [], GitHubConnection())

        self.assertEqual(projects.await_args.args[0], "Co to?")
        history = [ChatMessage(role="user", content="Atlas?")]
        messages = build_messages("Co to?", history, [], "focused")
        self.assertEqual(messages[-1]["content"], "Co to?")


class LabelTests(unittest.TestCase):
    def test_context_names_file_heading_and_page(self) -> None:
        context = format_context(
            [
                Document(
                    page_content="PyTorch",
                    metadata={"file_name": "skills.md", "heading": "Skills > ML"},
                ),
                Document(
                    page_content="Optics",
                    metadata={"file_name": "plan.pdf", "page": 3},
                ),
            ]
        )

        self.assertIn("[Document context: skills.md, Skills > ML]\nPyTorch", context)
        self.assertIn("[Document context: plan.pdf, page 3]\nOptics", context)

    def test_pieces_indexed_earlier_still_work(self) -> None:
        old = Document(page_content="CV", metadata={"file_name": "resume.md"})

        self.assertEqual(
            format_context([old, Document(page_content="Bare")]),
            "[Document context: resume.md]\nCV\n\n[Document context]\nBare",
        )

    def test_model_is_told_not_to_mention_labels(self) -> None:
        self.assertIn("never mention or quote these labels", get_system_prompt())


if __name__ == "__main__":
    unittest.main()
