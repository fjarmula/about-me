import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api import chat
from app.core import config


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    documents = sys.modules.get("app.sources.documents")
    if documents:
        documents.close_vector_db()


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


# After the home page, so that the OpenAPI paths keep their order.
app.include_router(chat.router)

# Vercel serves public/ from its CDN and excludes it from the function bundle.
# These mounts provide the same URLs during local development.
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
if PUBLIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=PUBLIC_DIR), name="public")
