import unittest
from unittest.mock import AsyncMock, patch

from app.assistant.agent import select_sources
from app.assistant.routing import classify_question
from app.assistant.types import RouteDecision
from app.sources.github import GitHubConnection


class FakeStructuredRouter:
    async def ainvoke(self, messages):
        question = messages[-1].content
        decisions = {
            "How can I contact Filip?": RouteDecision(route="profile"),
            "Where does Filip study?": RouteDecision(route="profile"),
            "What physics courses has Filip had?": RouteDecision(
                route="profile", retrieval_mode="broad"
            ),
            "What technologies does Filip know?": RouteDecision(
                route="profile", retrieval_mode="broad"
            ),
            "What is Filip's strongest project?": RouteDecision(route="combined"),
            "What projects has Filip worked on?": RouteDecision(
                route="combined", retrieval_mode="broad"
            ),
        }
        return decisions[question]


class FakeModel:
    def with_structured_output(self, schema):
        self.schema = schema
        return FakeStructuredRouter()


class RoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_router_returns_route_and_retrieval_mode(self) -> None:
        cases = {
            "How can I contact Filip?": ("profile", "focused"),
            "Where does Filip study?": ("profile", "focused"),
            "What physics courses has Filip had?": ("profile", "broad"),
            "What technologies does Filip know?": ("profile", "broad"),
            "What is Filip's strongest project?": ("combined", "focused"),
            "What projects has Filip worked on?": ("combined", "broad"),
        }
        model = FakeModel()

        for question, expected in cases.items():
            with self.subTest(question=question):
                decision = await classify_question(model, question, [])
                self.assertEqual((decision.route, decision.retrieval_mode), expected)

        self.assertIs(model.schema, RouteDecision)

    async def test_general_route_does_not_retrieve_sources(self) -> None:
        with (
            patch(
                "app.sources.documents.retrieve_documents", new=AsyncMock()
            ) as documents,
            patch("app.assistant.agent.get_github_tools", new=AsyncMock()) as github,
            patch("app.assistant.agent.read_projects", new=AsyncMock()) as projects,
        ):
            result = await select_sources(
                RouteDecision(route="general"),
                "Introduce yourself",
                [],
                GitHubConnection(),
            )

        self.assertEqual(result, ([], "", []))
        projects.assert_not_awaited()
        documents.assert_not_awaited()
        github.assert_not_awaited()

    async def test_combined_route_passes_broad_mode_to_retrieval(self) -> None:
        with (
            patch(
                "app.sources.documents.retrieve_documents",
                new=AsyncMock(return_value=[]),
            ) as documents,
            patch(
                "app.assistant.agent.get_github_tools",
                new=AsyncMock(return_value=[]),
            ),
            patch("app.assistant.agent.read_projects", new=AsyncMock(return_value="")),
        ):
            await select_sources(
                RouteDecision(route="combined", retrieval_mode="broad"),
                "What projects has Filip worked on?",
                [],
                GitHubConnection(),
            )

        documents.assert_awaited_once_with(
            "What projects has Filip worked on?",
            "broad",
        )


if __name__ == "__main__":
    unittest.main()
