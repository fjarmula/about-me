import asyncio
import logging
import math
import re
import time
from collections.abc import Callable, Sequence
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

from langchain_core.documents import Document
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_qdrant import QdrantVectorStore
from qdrant_client import QdrantClient, models

from app.core import config
from app.sources.types import RetrievalMode, SourceEvent

logger = logging.getLogger(__name__)
_EMBEDDING_BATCH_SIZE = 90
_EMBEDDING_MAX_ATTEMPTS = 3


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


def retry_delay(error: Exception) -> int | None:
    message = str(error)
    if "RESOURCE_EXHAUSTED" not in message:
        return None

    match = re.search(
        r"retry(?:Delay)?[^0-9]*([0-9]+(?:\.[0-9]+)?)(?:s\b|\s*seconds?)",
        message,
        re.IGNORECASE,
    )
    return math.ceil(float(match.group(1))) + 1 if match else 60


def embed_documents(documents: Sequence[Document]) -> list[list[float]]:
    embeddings = get_embeddings()
    vectors: list[list[float]] = []

    for start in range(0, len(documents), _EMBEDDING_BATCH_SIZE):
        batch = documents[start : start + _EMBEDDING_BATCH_SIZE]
        for attempt in range(1, _EMBEDDING_MAX_ATTEMPTS + 1):
            try:
                vectors.extend(
                    embeddings.embed_documents(
                        [document.page_content for document in batch],
                        batch_size=len(batch),
                    )
                )
                break
            except Exception as exc:
                delay = retry_delay(exc)
                if delay is None or attempt == _EMBEDDING_MAX_ATTEMPTS:
                    raise
                logger.warning(
                    "Embedding quota reached; retrying batch in %s seconds",
                    delay,
                )
                time.sleep(delay)

    return vectors


def replace_documents(documents: list[Document], ids: list[str]) -> None:
    if not documents:
        raise ValueError("At least one document is required for ingestion.")

    vectors = embed_documents(documents)
    if len(vectors) != len(documents) or len(ids) != len(documents):
        raise ValueError("Every document must have one vector and one ID.")

    client = get_qdrant_client()
    alias = config.VECTOR_DB_COLLECTION
    collection = f"{alias}_{uuid4().hex}"
    try:
        upload_collection(client, collection, documents, ids, vectors)
        replaced = next(
            (
                item.collection_name
                for item in client.get_aliases().aliases
                if item.alias_name == alias
            ),
            None,
        )
    except BaseException:
        discard_collection(client, collection)
        raise

    switch_alias(client, alias, collection, replaced)


def upload_collection(
    client: QdrantClient,
    collection: str,
    documents: list[Document],
    ids: list[str],
    vectors: list[list[float]],
) -> None:
    client.create_collection(
        collection_name=collection,
        vectors_config=models.VectorParams(
            size=len(vectors[0]),
            distance=models.Distance.COSINE,
        ),
    )
    client.upload_points(
        collection_name=collection,
        points=(
            models.PointStruct(
                id=document_id,
                vector=vector,
                payload={
                    "page_content": document.page_content,
                    "metadata": document.metadata,
                },
            )
            for document_id, document, vector in zip(ids, documents, vectors)
        ),
        wait=True,
    )
    count = client.count(collection_name=collection, exact=True).count
    # Equal chunks share an ID and are stored as one point.
    uploaded = len(set(ids))
    if count != uploaded:
        raise RuntimeError(f"Uploaded {uploaded} points, but found {count}.")


def discard_collection(client: QdrantClient, collection: str) -> None:
    """Delete an unused collection without hiding the error that led here."""
    try:
        client.delete_collection(collection)
    except Exception:
        logger.warning("Could not delete collection %s", collection, exc_info=True)


def switch_alias(
    client: QdrantClient,
    alias: str,
    collection: str,
    replaced: str | None,
) -> None:
    """Point the alias at the new collection and delete the one it replaced.

    From here on the new collection is never deleted: after an error it may
    already be in use, or be the only copy of the notes.
    """
    operations: list[models.AliasOperations] = []
    if replaced:
        operations.append(
            models.DeleteAliasOperation(
                delete_alias=models.DeleteAlias(alias_name=alias)
            )
        )
    operations.append(
        models.CreateAliasOperation(
            create_alias=models.CreateAlias(
                collection_name=collection, alias_name=alias
            )
        )
    )

    try:
        # An older version stored the notes in a collection with the alias's name.
        # It has to go before the alias can be made, which happens only once.
        if not replaced and client.collection_exists(alias):
            client.delete_collection(alias)
        client.update_collection_aliases(change_aliases_operations=operations)
    except Exception:
        logger.error(
            "Could not switch to the new notes. They are kept in %s; run again.",
            collection,
        )
        raise

    if replaced:
        discard_collection(client, replaced)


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


async def retrieve_documents(
    message: str,
    mode: RetrievalMode,
) -> list[Document] | None:
    """Return the matching documents, or None when they could not be read."""
    try:
        async with asyncio.timeout(config.DOCUMENTS_TIMEOUT):
            # A thread cannot be stopped. After the limit its result is dropped.
            return await asyncio.to_thread(retrieve_context, message, mode)
    except Exception:
        logger.exception("Could not retrieve document context")
        return None


async def read_documents(
    message: str,
    mode: RetrievalMode,
    report: Callable[[SourceEvent], None],
) -> list[Document] | None:
    if not is_vector_db_configured():
        return []
    report(SourceEvent(kind="documents", state="reading"))
    try:
        return await retrieve_documents(message, mode)
    finally:
        report(SourceEvent(kind="documents", state="done"))
