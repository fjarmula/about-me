import os
from pathlib import Path
from typing import NamedTuple

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

PROJECT_NAME = "Filip Jarmula's AI Assistant"
VERSION = "0.8.4"

GEMINI_MODEL = "gemini-3.5-flash"
# With the overview of the projects at hand, more thinking takes 5 s and adds little.
GEMINI_PROJECT_THINKING = "low"
GEMINI_ROUTER_MODEL = "gemini-3.5-flash-lite"
GEMINI_EMBEDDING_MODEL = "models/gemini-embedding-001"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

KNOWLEDGE_DIR = "knowledge"
VECTOR_DB_DIR = "data/qdrant"
VECTOR_DB_COLLECTION = "about_me_documents"
RAG_RESULTS = 5
RAG_BROAD_RESULTS = 10
RAG_BROAD_FETCH_K = 40

HISTORY_ITEM_CHARACTERS = 4_000

# Time limits in seconds.
ROUTER_TIMEOUT = 10
DOCUMENTS_TIMEOUT = 10
GITHUB_LOAD_TIMEOUT = 10
GITHUB_CALL_TIMEOUT = 10
GITHUB_OVERVIEW_TIMEOUT = 5
ANSWER_TIMEOUT = 60
# How long to leave GitHub alone after its tools could not be loaded.
GITHUB_RETRY_DELAY = 30

QDRANT_URL = os.getenv("QDRANT_URL")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")

GITHUB_MCP_URL = "https://api.githubcopilot.com/mcp/"
GITHUB_API_URL = "https://api.github.com"
GITHUB_USERNAME = "fjarmula"
# The overview of the projects that is read before the model starts.
GITHUB_OVERVIEW_LIFETIME = 300
GITHUB_OVERVIEW_COMMITS = 5
GITHUB_FULL_READMES = 3
GITHUB_README_CHARACTERS = 10_000
GITHUB_FILES_CHARACTERS = 4_000
GITHUB_EXCERPT_CHARACTERS = 1_000


class SharedRepository(NamedTuple):
    owner: str
    name: str
    note: str


# The only repositories of another owner that may be read. Never a whole organisation.
SHARED_REPOSITORIES = (
    SharedRepository("eigen-devs", "GreenWave", "Filip built it with a friend."),
    SharedRepository("eigen-devs", "BirdCLEF2026", "Filip built it with a friend."),
)
GITHUB_PERSONAL_ACCESS_TOKEN = os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN")

VERCEL = os.getenv("VERCEL") == "1"
