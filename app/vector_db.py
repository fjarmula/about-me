from functools import lru_cache
from pathlib import Path

from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient, models

from app.core import config
from app.custom_types import RetrievalMode


def project_path(path: str) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else config.PROJECT_ROOT / candidate


def is_vector_db_configured() -> bool:
    return bool(config.QDRANT_URL) or not config.VERCEL


@lru_cache
def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    if not config.GEMINI_API_KEY:
        raise RuntimeError("Set GEMINI_API_KEY before using the vector database.")

    return GoogleGenerativeAIEmbeddings(
        model=config.GEMINI_EMBEDDING_MODEL,
        api_key=config.GEMINI_API_KEY,
    )


@lru_cache
def get_qdrant_client() -> QdrantClient:
    if config.QDRANT_URL:
        return QdrantClient(
            url=config.QDRANT_URL,
            api_key=config.QDRANT_API_KEY,
        )

    path = project_path(config.VECTOR_DB_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(path))


def close_vector_db() -> None:
    if get_qdrant_client.cache_info().currsize:
        get_qdrant_client().close()
        get_qdrant_client.cache_clear()


def get_vector_store() -> QdrantVectorStore:
    return QdrantVectorStore(
        client=get_qdrant_client(),
        collection_name=config.VECTOR_DB_COLLECTION,
        embedding=get_embeddings(),
    )


def replace_documents(documents: list[Document], ids: list[str]) -> None:
    client = get_qdrant_client()
    collection = config.VECTOR_DB_COLLECTION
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


def retrieve_context(
    query: str,
    mode: RetrievalMode = "focused",
) -> list[Document]:
    if not is_vector_db_configured():
        return []

    client = get_qdrant_client()
    collection = config.VECTOR_DB_COLLECTION
    if not client.collection_exists(collection):
        return []

    vector_store = get_vector_store()
    if mode == "broad":
        return vector_store.max_marginal_relevance_search(
            query,
            k=config.RAG_BROAD_RESULTS,
            fetch_k=config.RAG_BROAD_FETCH_K,
        )
    return vector_store.similarity_search(query, k=config.RAG_RESULTS)
