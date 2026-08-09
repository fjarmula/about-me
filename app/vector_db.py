from functools import lru_cache
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.core.config import PROJECT_ROOT, settings

_META_QUESTIONS = {
    "hello",
    "hey",
    "hi",
    "how are you",
    "thank you",
    "thanks",
    "who are you",
    "what are you",
    "what is your name",
    "introduce yourself",
}


def project_path(path: str) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else PROJECT_ROOT / candidate


@lru_cache
def get_vector_store() -> Chroma:
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("Set GEMINI_API_KEY before using the vector database.")

    embeddings = GoogleGenerativeAIEmbeddings(
        model=settings.GEMINI_EMBEDDING_MODEL,
        api_key=settings.GEMINI_API_KEY,
    )
    return Chroma(
        collection_name=settings.VECTOR_DB_COLLECTION,
        embedding_function=embeddings,
        persist_directory=str(project_path(settings.VECTOR_DB_DIR)),
    )


def retrieve_context(query: str) -> list[Document]:
    if query.strip().lower().rstrip("?.!") in _META_QUESTIONS:
        return []

    vector_store = get_vector_store()
    if not vector_store.get(limit=1, include=[])["ids"]:
        return []
    return vector_store.similarity_search(query, k=settings.RAG_RESULTS)
