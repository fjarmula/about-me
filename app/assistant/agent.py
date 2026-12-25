import asyncio
from collections.abc import AsyncGenerator

from langchain.agents import create_agent
from langchain_core.documents import Document
from langchain_core.messages import SystemMessage
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI

from app.assistant.models import get_model, get_router_model
from app.assistant.prompts import build_messages, get_system_prompt
from app.assistant.routing import classify_question
from app.assistant.steps import GitHubReadingReporter, Report, ignore_step
from app.assistant.types import (
    AssistantAnswer,
    ChatMessage,
    GroundedAnswer,
    RouteDecision,
    RouteEvent,
    SourceInfo,
    StepEvent,
)
from app.sources.documents import read_documents
from app.sources.github import get_github_tools


async def answer_from_github(
    model: ChatGoogleGenerativeAI,
    messages: list[dict[str, str]],
    tools: list[BaseTool],
    report: Report = ignore_step,
) -> tuple[GroundedAnswer, bool]:
    result = await create_agent(
        model,
        tools,
        system_prompt=get_system_prompt(),
        response_format=GroundedAnswer,
    ).ainvoke(
        {"messages": messages},
        config={"callbacks": [GitHubReadingReporter(report)]},
    )
    tool_was_called = any(
        getattr(message, "type", None) == "tool" for message in result["messages"]
    )
    return result["structured_response"], tool_was_called


async def answer_without_github(
    model: ChatGoogleGenerativeAI,
    messages: list[dict[str, str]],
) -> GroundedAnswer:
    structured_model = model.with_structured_output(GroundedAnswer)
    return await structured_model.ainvoke(
        [SystemMessage(get_system_prompt()), *messages]
    )


async def select_sources(
    decision: RouteDecision,
    message: str,
    report: Report = ignore_step,
) -> tuple[list[Document], list[BaseTool]]:
    if decision.route == "profile":
        return await read_documents(message, decision.retrieval_mode, report), []
    if decision.route == "github":
        return [], await get_github_tools()
    if decision.route == "combined":
        documents, tools = await asyncio.gather(
            read_documents(message, decision.retrieval_mode, report),
            get_github_tools(),
        )
        return documents, tools
    return [], []


async def run_agent(
    message: str,
    history: list[ChatMessage] | None = None,
    report: Report = ignore_step,
) -> AssistantAnswer:
    conversation = history or []
    model = get_model()
    decision = await classify_question(get_router_model(), message, conversation)
    report(RouteEvent(route=decision.route))
    documents, tools = await select_sources(decision, message, report)
    messages = build_messages(
        message,
        conversation,
        documents,
        decision.retrieval_mode,
    )

    if tools:
        answer, tool_was_called = await answer_from_github(
            model, messages, tools, report
        )
    else:
        answer = await answer_without_github(model, messages)
        tool_was_called = False

    reply = answer.reply.strip()
    if not reply:
        raise RuntimeError("The model returned an empty response.")

    sources: list[SourceInfo] = []
    if answer.used_documents and documents:
        sources.append(SourceInfo(kind="documents", label="Vector DB"))
    if answer.used_github and tool_was_called:
        sources.append(SourceInfo(kind="github", label="GitHub search"))

    return AssistantAnswer(reply=reply, sources=sources)


async def stream_agent(
    message: str,
    history: list[ChatMessage] | None = None,
) -> AsyncGenerator[StepEvent | AssistantAnswer]:
    """Yield each step of run_agent as it happens, then the finished answer.

    Closing the generator cancels the work that is still running.
    """
    steps: asyncio.Queue[StepEvent | None] = asyncio.Queue()
    task = asyncio.create_task(run_agent(message, history, steps.put_nowait))
    task.add_done_callback(lambda _: steps.put_nowait(None))
    try:
        while (step := await steps.get()) is not None:
            yield step
        yield await task
    finally:
        task.cancel()
