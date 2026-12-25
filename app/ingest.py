import argparse
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic import BaseModel
from pypdf import PdfReader

from app.core import config
from app.sources.documents import close_vector_db, project_path, replace_documents

SUPPORTED_SUFFIXES = {".pdf", ".txt", ".md"}
FILE_TYPES = {".pdf": "pdf", ".txt": "text", ".md": "markdown"}


class IngestionResult(BaseModel):
    files: int
    source_documents: int
    chunks: int


def build_metadata(path: Path, source_root: Path) -> dict[str, str]:
    return {
        "source": str(path.relative_to(source_root)),
        "file_name": path.name,
        "file_type": FILE_TYPES[path.suffix.lower()],
    }


def load_pdf(path: Path, source_root: Path) -> list[Document]:
    file_metadata = build_metadata(path, source_root)
    documents = []
    for page_number, page in enumerate(PdfReader(path).pages, start=1):
        text = page.extract_text()
        if text and text.strip():
            documents.append(
                Document(
                    page_content=text,
                    metadata={**file_metadata, "page": page_number},
                )
            )
    return documents


def load_text(path: Path, source_root: Path) -> list[Document]:
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return []
    return [
        Document(
            page_content=text,
            metadata=build_metadata(path, source_root),
        )
    ]


def load_document(path: Path, source_root: Path) -> list[Document]:
    if path.suffix.lower() == ".pdf":
        return load_pdf(path, source_root)
    return load_text(path, source_root)


def find_documents(source_root: Path) -> list[Path]:
    return sorted(
        path
        for path in source_root.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    )


def document_id(document: Document) -> str:
    identity = "|".join(
        (
            str(document.metadata.get("source", "")),
            str(document.metadata.get("page", "")),
            str(document.metadata.get("start_index", "")),
            document.page_content,
        )
    )
    return str(uuid5(NAMESPACE_URL, identity))


def ingest_documents(source_dir: Path | None = None) -> IngestionResult:
    source_root = (source_dir or project_path(config.KNOWLEDGE_DIR)).resolve()
    source_root.mkdir(parents=True, exist_ok=True)
    paths = find_documents(source_root)
    if not paths:
        raise FileNotFoundError(
            f"No supported knowledge files found in {source_root}. "
            "Add PDF, TXT, or Markdown files and try again."
        )

    documents = []
    for path in paths:
        documents.extend(load_document(path, source_root))

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=900,
        chunk_overlap=120,
        add_start_index=True,
    )
    chunks = splitter.split_documents(documents)
    if not chunks:
        raise ValueError("The documents did not contain any extractable text.")

    replace_documents(chunks, [document_id(chunk) for chunk in chunks])

    return IngestionResult(
        files=len(paths),
        source_documents=len(documents),
        chunks=len(chunks),
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build the Qdrant database from supported knowledge files."
    )
    parser.add_argument(
        "--source",
        type=Path,
        help="Optional document directory (defaults to KNOWLEDGE_DIR).",
    )
    args = parser.parse_args()

    try:
        result = ingest_documents(args.source)
    except (FileNotFoundError, ValueError) as exc:
        parser.error(str(exc))
    finally:
        close_vector_db()

    print(
        f"Indexed {result.files} file(s), {result.source_documents} source document(s), "
        f"and {result.chunks} chunk(s)."
    )


if __name__ == "__main__":
    main()
