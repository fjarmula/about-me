import logging
import sys
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core import config
from app.custom_types import (
    AgentConfigurationError,
    AnswerEvent,
    AssistantAnswer,
    ChatEvent,
    ChatRequest,
    ChatResponse,
    ErrorEvent,
)

logger = logging.getLogger(__name__)


def is_quota_error(error: Exception) -> bool:
    return "RESOURCE_EXHAUSTED" in str(error)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    vector_db = sys.modules.get("app.vector_db")
    if vector_db:
        vector_db.close_vector_db()


app = FastAPI(
    title=config.PROJECT_NAME,
    description=config.PROJECT_NAME,
    version=config.VERSION,
    lifespan=lifespan,
)

APP_DIR = Path(__file__).parent
PUBLIC_DIR = APP_DIR.parent / "public"
STATIC_DIR = PUBLIC_DIR / "static"
templates = Jinja2Templates(directory=APP_DIR / "templates")


@app.get("/", response_class=HTMLResponse)
def read_root(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "chat_enabled": bool(config.GEMINI_API_KEY),
            "documents_enabled": bool(config.QDRANT_URL) or not config.VERCEL,
            "github_enabled": bool(
                config.GITHUB_PERSONAL_ACCESS_TOKEN and config.GITHUB_USERNAME
            ),
            "app_version": config.VERSION,
        },
    )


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
    logger.error("Chat provider request failed", exc_info=error)
    return HTTPException(
        status_code=502,
        detail="The assistant is temporarily unavailable. Please try again.",
    )


@app.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest) -> ChatResponse:
    from app.agent import run_agent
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
        from app.agent import stream_agent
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


@app.post(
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


# Vercel serves public/ from its CDN and excludes it from the function bundle.
# These mounts provide the same URLs during local development.
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
if PUBLIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=PUBLIC_DIR), name="public")
