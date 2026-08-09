import re

from markdown_it import MarkdownIt

_markdown = MarkdownIt("commonmark", {"html": False, "breaks": True})
_inline_bullet = re.compile(r"(?<!\n)\s+\*\s+(?=\*\*)")
_inline_number = re.compile(r"(?<!\n)\s+(?=\d+\.\s+\*\*)")


def normalize_markdown(text: str) -> str:
    """Repair list markers that models occasionally place inside paragraphs."""
    text = _inline_bullet.sub("\n\n- ", text)
    return _inline_number.sub("\n\n", text)


def render_markdown(text: str) -> str:
    return _markdown.render(normalize_markdown(text))
