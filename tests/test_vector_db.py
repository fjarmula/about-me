import unittest
from unittest.mock import Mock, patch

from langchain_core.documents import Document

from app.sources.documents import (
    embed_documents,
    replace_documents,
    retrieve_context,
    retry_delay,
)


class VectorDatabaseTests(unittest.TestCase):
    def test_extracts_embedding_quota_retry_delay(self) -> None:
        error = RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 29.537 seconds.")

        self.assertEqual(retry_delay(error), 31)
        self.assertIsNone(retry_delay(RuntimeError("Connection failed")))

    @patch("app.sources.documents.time.sleep")
    @patch("app.sources.documents.get_embeddings")
    def test_embedding_batch_retries_after_quota_error(
        self,
        get_embeddings: Mock,
        sleep: Mock,
    ) -> None:
        quota_error = RuntimeError("429 RESOURCE_EXHAUSTED. Please retry in 2.2s.")
        get_embeddings.return_value.embed_documents.side_effect = [
            quota_error,
            [[0.1, 0.2]],
        ]

        vectors = embed_documents([Document(page_content="Profile")])

        self.assertEqual(vectors, [[0.1, 0.2]])
        sleep.assert_called_once_with(4)

    @patch("app.sources.documents.get_qdrant_client")
    @patch("app.sources.documents.embed_documents", side_effect=RuntimeError("quota"))
    def test_failed_embeddings_preserve_existing_collection(
        self,
        _embed: Mock,
        get_client: Mock,
    ) -> None:
        with self.assertRaises(RuntimeError):
            replace_documents([Document(page_content="Profile")], ["id"])

        get_client.assert_not_called()

    @patch("app.sources.documents.get_qdrant_client")
    @patch("app.sources.documents.embed_documents", return_value=[[0.1, 0.2]])
    def test_replacement_uploads_precomputed_vectors(
        self,
        _embed: Mock,
        get_client: Mock,
    ) -> None:
        document = Document(
            page_content="Profile",
            metadata={"source": "profile.md"},
        )
        client = get_client.return_value
        client.collection_exists.return_value = True

        replace_documents([document], ["document-id"])

        client.delete_collection.assert_called_once()
        create_call = client.create_collection.call_args.kwargs
        self.assertEqual(create_call["vectors_config"].size, 2)
        upload_call = client.upload_points.call_args.kwargs
        point = next(iter(upload_call["points"]))
        self.assertEqual(point.id, "document-id")
        self.assertEqual(point.vector, [0.1, 0.2])
        self.assertEqual(point.payload["metadata"], {"source": "profile.md"})

    @patch("app.sources.documents.get_qdrant_client")
    @patch("app.sources.documents.is_vector_db_configured", return_value=False)
    def test_unavailable_database_returns_empty(
        self,
        _is_configured: Mock,
        get_client: Mock,
    ) -> None:
        self.assertEqual(retrieve_context("What does Filip study?"), [])
        get_client.assert_not_called()

    @patch("app.sources.documents.get_vector_store")
    @patch("app.sources.documents.get_qdrant_client")
    @patch("app.sources.documents.is_vector_db_configured", return_value=True)
    def test_missing_collection_returns_empty(
        self,
        _is_configured: Mock,
        get_client: Mock,
        get_store: Mock,
    ) -> None:
        get_client.return_value.collection_exists.return_value = False

        self.assertEqual(retrieve_context("What does Filip study?"), [])
        get_store.assert_not_called()

    @patch("app.sources.documents.get_vector_store")
    @patch("app.sources.documents.get_qdrant_client")
    @patch("app.sources.documents.is_vector_db_configured", return_value=True)
    def test_retrieval_does_not_classify_meta_questions(
        self,
        _is_configured: Mock,
        get_client: Mock,
        get_store: Mock,
    ) -> None:
        expected = [Document(page_content="Hello")]
        get_client.return_value.collection_exists.return_value = True
        get_store.return_value.similarity_search.return_value = expected

        self.assertEqual(retrieve_context("hello"), expected)
        get_store.return_value.similarity_search.assert_called_once_with("hello", k=5)
        get_store.return_value.max_marginal_relevance_search.assert_not_called()

    @patch("app.sources.documents.get_vector_store")
    @patch("app.sources.documents.get_qdrant_client")
    @patch("app.sources.documents.is_vector_db_configured", return_value=True)
    def test_broad_retrieval_uses_mmr(
        self,
        _is_configured: Mock,
        get_client: Mock,
        get_store: Mock,
    ) -> None:
        expected = [Document(page_content="Mechanics")]
        get_client.return_value.collection_exists.return_value = True
        get_store.return_value.max_marginal_relevance_search.return_value = expected

        self.assertEqual(retrieve_context("physics courses", "broad"), expected)
        get_store.return_value.max_marginal_relevance_search.assert_called_once_with(
            "physics courses",
            k=10,
            fetch_k=40,
        )
        get_store.return_value.similarity_search.assert_not_called()


if __name__ == "__main__":
    unittest.main()
