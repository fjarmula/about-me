import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from langchain_core.documents import Document
from langchain_core.embeddings import FakeEmbeddings
from qdrant_client import QdrantClient, models

from app.core import config
from app.sources import documents
from app.sources.documents import (
    embed_documents,
    replace_documents,
    retrieve_context,
    retry_delay,
)

NAME = config.VECTOR_DB_COLLECTION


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


class Embeddings(FakeEmbeddings):
    """Made-up vectors, so that nothing is sent to the provider."""

    def embed_documents(self, texts, **_):
        return [[1.0, 0.0, 0.0] for _ in texts]

    def embed_query(self, text):
        return [1.0, 0.0, 0.0]


class ReplacementTests(unittest.TestCase):
    """Replaces the notes in a real local Qdrant in a temporary folder."""

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.client = QdrantClient(path=folder.name)
        self.addCleanup(self.client.close)
        for name, value in (
            ("get_qdrant_client", lambda: self.client),
            ("get_embeddings", lambda: Embeddings(size=3)),
            ("is_vector_db_configured", lambda: True),
        ):
            item = patch.object(documents, name, value)
            item.start()
            self.addCleanup(item.stop)

    def replace(self, text: str) -> None:
        replace_documents([Document(page_content=text)], [str(uuid4())])

    def notes(self) -> list[str]:
        return [document.page_content for document in retrieve_context("Filip")]

    def collections(self) -> list[str]:
        return [item.name for item in self.client.get_collections().collections]

    def make_plain_collection(self) -> None:
        """What the hosted database holds today."""
        self.client.create_collection(
            NAME, models.VectorParams(size=3, distance=models.Distance.COSINE)
        )
        self.client.upsert(
            NAME,
            [
                models.PointStruct(
                    id=str(uuid4()),
                    vector=[1.0, 0.0, 0.0],
                    payload={"page_content": "old", "metadata": {}},
                )
            ],
        )

    def assert_alias_for_one_collection(self) -> str:
        [alias] = self.client.get_aliases().aliases
        self.assertEqual(alias.alias_name, NAME)
        self.assertEqual(self.collections(), [alias.collection_name])
        self.assertTrue(self.client.collection_exists(NAME))
        return alias.collection_name

    def test_first_run_turns_the_collection_into_an_alias(self) -> None:
        self.make_plain_collection()

        self.replace("new")

        self.assert_alias_for_one_collection()
        self.assertEqual(self.notes(), ["new"])

    def test_every_run_switches_to_a_new_collection_in_one_call(self) -> None:
        self.replace("first")
        first = self.assert_alias_for_one_collection()

        with patch.object(
            self.client,
            "update_collection_aliases",
            wraps=self.client.update_collection_aliases,
        ) as switch:
            self.replace("second")

        switch.assert_called_once()
        self.assertNotEqual(self.assert_alias_for_one_collection(), first)
        self.assertEqual(self.notes(), ["second"])

    def assert_old_notes_survive(self, **failure) -> None:
        for prepare in (self.make_plain_collection, lambda: self.replace("old")):
            with self.subTest(prepare=prepare):
                for name in self.collections():
                    self.client.delete_collection(name)
                prepare()
                before = self.collections()

                with (
                    patch.object(self.client, **failure),
                    self.assertRaises((RuntimeError, ValueError)),
                ):
                    self.replace("new")

                self.assertEqual(self.collections(), before)
                self.assertEqual(self.notes(), ["old"])

    def test_points_keep_their_ids_and_metadata(self) -> None:
        identifier = str(uuid4())
        document = Document(page_content="CV", metadata={"page": 2})

        replace_documents([document], [identifier])

        [point], _ = self.client.scroll(NAME)
        self.assertEqual(point.id, identifier)
        self.assertEqual(point.payload, {"page_content": "CV", "metadata": {"page": 2}})

    def test_equal_chunks_do_not_fail_the_count(self) -> None:
        identifier = str(uuid4())
        document = Document(page_content="CV")

        replace_documents([document, document], [identifier, identifier])

        self.assertEqual(self.notes(), ["CV"])

    def test_failed_upload_keeps_the_old_notes(self) -> None:
        self.assert_old_notes_survive(
            attribute="upload_points", side_effect=RuntimeError("connection lost")
        )

    def test_missing_points_keep_the_old_notes(self) -> None:
        self.assert_old_notes_survive(attribute="upload_points", new=Mock())

    def test_failed_switch_never_deletes_the_new_collection(self) -> None:
        self.make_plain_collection()

        with (
            patch.object(
                self.client,
                "update_collection_aliases",
                side_effect=RuntimeError("connection lost"),
            ),
            self.assertLogs("app.sources.documents", "ERROR"),
            self.assertRaises(RuntimeError),
        ):
            self.replace("new")

        self.assertEqual(len(self.collections()), 1)


if __name__ == "__main__":
    unittest.main()
