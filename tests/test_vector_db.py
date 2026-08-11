import unittest
from unittest.mock import Mock, patch

from langchain_core.documents import Document

from app.vector_db import retrieve_context


class VectorDatabaseTests(unittest.TestCase):
    @patch("app.vector_db.get_qdrant_client")
    @patch("app.vector_db.is_vector_db_configured", return_value=False)
    def test_unavailable_database_returns_empty(
        self,
        _is_configured: Mock,
        get_client: Mock,
    ) -> None:
        self.assertEqual(retrieve_context("What does Filip study?"), [])
        get_client.assert_not_called()

    @patch("app.vector_db.get_vector_store")
    @patch("app.vector_db.get_qdrant_client")
    @patch("app.vector_db.is_vector_db_configured", return_value=True)
    def test_missing_collection_returns_empty(
        self,
        _is_configured: Mock,
        get_client: Mock,
        get_store: Mock,
    ) -> None:
        get_client.return_value.collection_exists.return_value = False

        self.assertEqual(retrieve_context("What does Filip study?"), [])
        get_store.assert_not_called()

    @patch("app.vector_db.get_vector_store")
    @patch("app.vector_db.get_qdrant_client")
    @patch("app.vector_db.is_vector_db_configured", return_value=True)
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

    @patch("app.vector_db.get_vector_store")
    @patch("app.vector_db.get_qdrant_client")
    @patch("app.vector_db.is_vector_db_configured", return_value=True)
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
