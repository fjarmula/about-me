import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.agent import AgentConfigurationError, run_agent
from app.core.config import settings
from app.custom_types import ChatRequest, ChatResponse
from app.github_mcp import is_github_configured
from app.markdown_renderer import render_markdown
from app.vector_db import close_vector_db, is_vector_db_configured

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    close_vector_db()


app = FastAPI(
    title=settings.PROJECT_NAME,
    description=settings.PROJECT_NAME,
    version=settings.VERSION,
    lifespan=lifespan,
)

APP_DIR = Path(__file__).parent
PUBLIC_DIR = APP_DIR.parent / "public"
templates = Jinja2Templates(directory=APP_DIR / "templates")


@app.get("/", response_class=HTMLResponse)
def read_root(request: Request):
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "chat_enabled": bool(settings.GEMINI_API_KEY),
            "documents_enabled": is_vector_db_configured(),
            "github_enabled": is_github_configured(),
            "app_version": settings.VERSION,
        },
    )


@app.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest) -> ChatResponse:
    try:
        result = await run_agent(payload.message, payload.history)
    except AgentConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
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


# Vercel serves public/ from its CDN. This fallback serves the same root URLs locally.
if PUBLIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=PUBLIC_DIR), name="public")
