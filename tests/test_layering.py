import ast
import unittest

from app.core import config

# Each part may import only the parts listed after it.
PARTS = ("api", "assistant", "sources", "core")


def imported_modules(source: str) -> set[str]:
    modules = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level + (node.module or "")
            modules.update(f"{prefix}.{alias.name}" for alias in node.names)
    return modules


class LayeringTests(unittest.TestCase):
    def test_imports_go_one_way(self) -> None:
        for position, part in enumerate(PARTS):
            allowed = tuple(f"app.{name}." for name in PARTS[position:])
            if part == "api":
                allowed += ("app.markdown_renderer.",)
            for path in (config.PROJECT_ROOT / "app" / part).rglob("*.py"):
                with self.subTest(path=path.name, part=part):
                    modules = imported_modules(path.read_text(encoding="utf-8"))
                    wrong = sorted(
                        module
                        for module in modules
                        if module.startswith(("app.", "."))
                        and not module.startswith(allowed)
                    )
                    self.assertEqual(wrong, [])


if __name__ == "__main__":
    unittest.main()
