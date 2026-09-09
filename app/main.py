import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core import config
from app.custom_types import ChatRequest, ChatResponse, AgentConfigurationError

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


@app.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest) -> ChatResponse:
    from app.agent import run_agent
    from app.markdown_renderer import render_markdown

    try:
        result = await run_agent(payload.message, payload.history)
    except AgentConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        if is_quota_error(exc):
            logger.warning("Chat provider quota exhausted")
            raise HTTPException(
                status_code=429,
                detail=(
                    "The assistant has reached its current usage limit. "
                    "Please try again later."
                ),
            ) from exc
        logger.exception("Chat provider request failed")
        raise HTTPException(
            status_code=502,
            detail="The assistant is temporarily unavailable. Please try again.",
        ) from exc

    return ChatResponse(
        reply=result.reply,
        reply_html=render_markdown(result.reply),
        sources=result.sources,
    )


# Vercel serves public/ from its CDN and excludes it from the function bundle.
# These mounts provide the same URLs during local development.
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
if PUBLIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=PUBLIC_DIR), name="public")
