from collections.abc import Callable
from typing import Any

from langchain_core.callbacks import AsyncCallbackHandler

from app.assistant.types import StepEvent
from app.sources.types import SourceEvent

Report = Callable[[StepEvent], None]


def ignore_step(_: StepEvent) -> None:
    """Default for callers that only need the finished answer."""


class GitHubReadingReporter(AsyncCallbackHandler):
    """Reports GitHub as being read while at least one tool call is running."""

    def __init__(self, report: Report) -> None:
        self._report = report
        self._running = 0

    async def on_tool_start(self, *_: Any, **__: Any) -> None:
        self._running += 1
        if self._running == 1:
            self._report(SourceEvent(kind="github", state="reading"))

    async def on_tool_end(self, *_: Any, **__: Any) -> None:
        self._running -= 1
        if self._running == 0:
            self._report(SourceEvent(kind="github", state="done"))

    async def on_tool_error(self, *_: Any, **__: Any) -> None:
        await self.on_tool_end()

    def close(self) -> None:
        """End the reading if a tool call was stopped before it could."""
        if self._running > 0:
            self._running = 0
            self._report(SourceEvent(kind="github", state="done"))
