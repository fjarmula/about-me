import unittest
from unittest.mock import AsyncMock, patch

from app.agent import select_sources


class RoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_general_route_does_not_retrieve_sources(self) -> None:
        with (
            patch("app.agent.retrieve_documents", new=AsyncMock()) as documents,
            patch("app.agent.get_github_tools", new=AsyncMock()) as github,
        ):
            result = await select_sources("general", "Introduce yourself")

        self.assertEqual(result, ([], []))
        documents.assert_not_awaited()
        github.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
