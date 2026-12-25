import subprocess
import sys
import unittest

from app.core import config

HEAVY_MODULES = ("langchain", "langchain_core", "google.genai", "qdrant_client")


class LazyImportTests(unittest.TestCase):
    def test_loading_the_app_imports_no_ai_library(self) -> None:
        code = (
            "import sys, app.main\n"
            f"print(*[name for name in {HEAVY_MODULES!r} if name in sys.modules])"
        )

        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=config.PROJECT_ROOT,
            capture_output=True,
            text=True,
            check=True,
        )

        self.assertEqual(result.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
