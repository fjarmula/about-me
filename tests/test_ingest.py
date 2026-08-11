import tempfile
import unittest
from pathlib import Path

from langchain_core.documents import Document

from app.ingest import document_id, find_documents, load_text


class IngestionTests(unittest.TestCase):
    def test_discovers_markdown_files(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            markdown = root / "profile.md"
            markdown.write_text("# Profile", encoding="utf-8")
            (root / "ignored.json").write_text("{}", encoding="utf-8")

            self.assertEqual(find_documents(root), [markdown])

    def test_empty_text_files_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            empty_file = root / "empty.md"
            empty_file.write_text("  \n", encoding="utf-8")

            self.assertEqual(load_text(empty_file, root), [])

    def test_markdown_metadata_supports_future_citations(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            markdown = root / "education.md"
            markdown.write_text("AGH", encoding="utf-8")

            document = load_text(markdown, root)[0]

            self.assertEqual(
                document.metadata,
                {
                    "source": "education.md",
                    "file_name": "education.md",
                    "file_type": "markdown",
                },
            )

    def test_document_ids_are_deterministic(self) -> None:
        document = Document(
            page_content="Stable content",
            metadata={"source": "profile.md", "start_index": 0},
        )

        self.assertEqual(document_id(document), document_id(document))


if __name__ == "__main__":
    unittest.main()
