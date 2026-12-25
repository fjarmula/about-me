import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from langchain_core.documents import Document

from app.ingest import (
    document_id,
    find_documents,
    load_pdf,
    load_text,
    split_documents,
)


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

    def test_citation_markers_and_space_only_lines_are_removed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notes = root / "notes.md"
            notes.write_text(
                "# Skills[cite: 1]\n   \n* SQL [cite: 1, 2]\n[cite_start]* C++\n"
                "  [cite: 3]\n\nSee [1].",
                encoding="utf-8",
            )

            text = load_text(notes, root)[0].page_content

        self.assertEqual(text, "# Skills\n* SQL\n* C++\n\nSee [1].")

    def test_pdf_text_is_cleaned(self) -> None:
        page = Mock()
        page.extract_text.return_value = "Mechanics [cite: 2]\n \nOptics"

        with patch("app.ingest.PdfReader", return_value=Mock(pages=[page])):
            documents = load_pdf(Path("root/plan.pdf"), Path("root"))

        self.assertEqual(documents[0].page_content, "Mechanics\nOptics")

    def test_markdown_pieces_carry_their_heading_path(self) -> None:
        document = Document(
            page_content=(
                "# Skills\n\n## Machine Learning\n\n* PyTorch\n\n"
                "## Languages\n\n" + "Polish and English. " * 100
            ),
            metadata={"file_name": "skills.md", "file_type": "markdown"},
        )

        chunks = split_documents([document])

        self.assertEqual(chunks[0].metadata["heading"], "Skills > Machine Learning")
        self.assertEqual(chunks[0].page_content, "Skills > Machine Learning\n* PyTorch")
        self.assertGreater(len(chunks), 2)
        for chunk in chunks[1:]:
            self.assertEqual(chunk.metadata["heading"], "Skills > Languages")
            self.assertTrue(chunk.page_content.startswith("Skills > Languages\n"))

    def test_long_sections_are_cut_between_paragraphs(self) -> None:
        first, second = "Mechanics. " * 50, "Statistics. " * 50
        document = Document(
            page_content=f"## Modules\n\n{first.strip()}\n\n{second.strip()}",
            metadata={"file_type": "markdown"},
        )

        chunks = split_documents([document])

        self.assertEqual(
            [c.page_content for c in chunks],
            [f"Modules\n{first.strip()}", f"Modules\n{second.strip()}"],
        )

    def test_headings_with_nothing_under_them_are_kept(self) -> None:
        document = Document(
            page_content="# Profile\n\n## Based in Krakow\n\n## Work\n\nText",
            metadata={"file_type": "markdown"},
        )

        text = "\n".join(c.page_content for c in split_documents([document]))

        self.assertIn("Based in Krakow", text)

    def test_text_and_pdf_files_are_not_split_by_headings(self) -> None:
        for file_type in ("text", "pdf"):
            document = Document(
                page_content="# A\n\ntext\n\n## B\n\nmore",
                metadata={"file_type": file_type},
            )

            chunks = split_documents([document])

            self.assertEqual([c.page_content for c in chunks], [document.page_content])
            self.assertNotIn("heading", chunks[0].metadata)


if __name__ == "__main__":
    unittest.main()
