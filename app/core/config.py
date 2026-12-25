import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

PROJECT_NAME = "Filip Jarmula's AI Assistant"
VERSION = "0.8.2"

GEMINI_MODEL = "gemini-3.5-flash"
GEMINI_ROUTER_MODEL = "gemini-3.5-flash-lite"
GEMINI_EMBEDDING_MODEL = "models/gemini-embedding-001"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

KNOWLEDGE_DIR = "knowledge"
VECTOR_DB_DIR = "data/qdrant"
VECTOR_DB_COLLECTION = "about_me_documents"
RAG_RESULTS = 5
RAG_BROAD_RESULTS = 10
RAG_BROAD_FETCH_K = 40

QDRANT_URL = os.getenv("QDRANT_URL")
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY")

GITHUB_MCP_URL = "https://api.githubcopilot.com/mcp/"
GITHUB_USERNAME = "fjarmula"
GITHUB_PERSONAL_ACCESS_TOKEN = os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN")

VERCEL = os.getenv("VERCEL") == "1"
