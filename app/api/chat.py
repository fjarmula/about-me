import logging
from collections.abc import AsyncGenerator
from contextlib import aclosing

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.api.schemas import (
    AnswerEvent,
    ChatEvent,
    ChatRequest,
    ChatResponse,
    ErrorEvent,
)
from app.assistant.types import (
    AgentConfigurationError,
    AnswerTimeoutError,
    AssistantAnswer,
    is_quota_error,
)

logger = logging.getLogger(__name__)
router = APIRouter()


def to_http_error(error: Exception) -> HTTPException:
    """Log a failed answer and describe it without internal details."""
    if isinstance(error, AgentConfigurationError):
        return HTTPException(status_code=503, detail=str(error))
    if is_quota_error(error):
        logger.warning("Chat provider quota exhausted")
        return HTTPException(
            status_code=429,
            detail=(
                "The assistant has reached its current usage limit. "
                "Please try again later."
            ),
        )
    if isinstance(error, AnswerTimeoutError):
        logger.warning("Answer took too long", exc_info=error)
        return HTTPException(
            status_code=504,
            detail="The assistant took too long to answer. Please try again.",
        )
    logger.error("Chat provider request failed", exc_info=error)
    return HTTPException(
        status_code=502,
        detail="The assistant is temporarily unavailable. Please try again.",
    )


@router.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest) -> ChatResponse:
    from app.assistant.agent import run_agent
    from app.markdown_renderer import render_markdown

    try:
        result = await run_agent(payload.message, payload.history)
    except Exception as exc:
        raise to_http_error(exc) from exc

    return ChatResponse(
        reply=result.reply,
        reply_html=render_markdown(result.reply),
        sources=result.sources,
    )


async def stream_events(payload: ChatRequest) -> AsyncGenerator[ChatEvent]:
    try:
        from app.assistant.agent import stream_agent
        from app.markdown_renderer import render_markdown

        async with aclosing(stream_agent(payload.message, payload.history)) as steps:
            async for step in steps:
                if isinstance(step, AssistantAnswer):
                    yield AnswerEvent(
                        reply=step.reply,
                        reply_html=render_markdown(step.reply),
                        sources=step.sources,
                    )
                else:
                    yield step
    except Exception as exc:
        logger.debug("Answer stream failed", exc_info=exc)
        error = to_http_error(exc)
        yield ErrorEvent(status=error.status_code, detail=error.detail)


@router.post(
    "/chat/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "One JSON event per line, ending with an answer or an error.",
            "content": {"application/x-ndjson": {}},
        }
    },
)
async def chat_stream(payload: ChatRequest) -> StreamingResponse:
    async def lines() -> AsyncGenerator[str]:
        async with aclosing(stream_events(payload)) as events:
            async for event in events:
                yield event.model_dump_json() + "\n"

    return StreamingResponse(
        lines(),
        media_type="application/x-ndjson",
        # Ask proxies to pass every line on at once, uncompressed and unbuffered.
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )
