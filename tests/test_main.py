import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app


class ChatEndpointTests(unittest.TestCase):
    def test_quota_error_returns_clear_rate_limit_response(self) -> None:
        error = RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")

        with (
            patch("app.assistant.agent.run_agent", new=AsyncMock(side_effect=error)),
            TestClient(app) as client,
        ):
            response = client.post(
                "/chat",
                json={"message": "Hello", "history": []},
            )

        self.assertEqual(response.status_code, 429)
        self.assertEqual(
            response.json()["detail"],
            "The assistant has reached its current usage limit. "
            "Please try again later.",
        )


if __name__ == "__main__":
    unittest.main()
