from functools import lru_cache
from pathlib import Path

from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient, models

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


def is_vector_db_configured() -> bool:
    return bool(settings.QDRANT_URL) or not settings.VERCEL


@lru_cache
def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("Set GEMINI_API_KEY before using the vector database.")

    return GoogleGenerativeAIEmbeddings(
        model=settings.GEMINI_EMBEDDING_MODEL,
        api_key=settings.GEMINI_API_KEY,
    )


@lru_cache
def get_qdrant_client() -> QdrantClient:
    if settings.QDRANT_URL:
        return QdrantClient(
            url=settings.QDRANT_URL,
            api_key=settings.QDRANT_API_KEY,
        )

    path = project_path(settings.VECTOR_DB_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(path))


def close_vector_db() -> None:
    if get_qdrant_client.cache_info().currsize:
        get_qdrant_client().close()
        get_qdrant_client.cache_clear()


def get_vector_store() -> QdrantVectorStore:
    return QdrantVectorStore(
        client=get_qdrant_client(),
        collection_name=settings.VECTOR_DB_COLLECTION,
        embedding=get_embeddings(),
    )


def replace_documents(documents: list[Document], ids: list[str]) -> None:
    client = get_qdrant_client()
    collection = settings.VECTOR_DB_COLLECTION
    if client.collection_exists(collection):
        client.delete_collection(collection)

    vector_size = len(get_embeddings().embed_query("vector size"))
    client.create_collection(
        collection_name=collection,
        vectors_config=models.VectorParams(
            size=vector_size,
            distance=models.Distance.COSINE,
        ),
    )
    get_vector_store().add_documents(documents, ids=ids)


def retrieve_context(query: str) -> list[Document]:
    if not is_vector_db_configured():
        return []
    if query.strip().lower().rstrip("?.!") in _META_QUESTIONS:
        return []

    client = get_qdrant_client()
    collection = settings.VECTOR_DB_COLLECTION
    if not client.collection_exists(collection):
        return []
    if client.count(collection_name=collection).count == 0:
        return []
    return get_vector_store().similarity_search(query, k=settings.RAG_RESULTS)
