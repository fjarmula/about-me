from langchain_core.documents import Document

from app.assistant.types import ChatMessage
from app.core import config
from app.sources.types import RetrievalMode


def load_prompt(name: str) -> str:
    return (config.PROJECT_ROOT / "prompts" / name).read_text(encoding="utf-8")


SYSTEM_PROMPT = load_prompt("SYSTEM_PROMPT.md")
ROUTER_PROMPT = load_prompt("ROUTER_PROMPT.md")


def format_context(documents: list[Document]) -> str:
    def format_document(document: Document) -> str:
        page = document.metadata.get("page")
        label = "Document context" + (f", page {page}" if page else "")
        return f"[{label}]\n{document.page_content}"

    return "\n\n".join(map(format_document, documents))


def build_messages(
    question: str,
    history: list[ChatMessage],
    documents: list[Document],
    retrieval_mode: RetrievalMode,
) -> list[dict[str, str]]:
    context = format_context(documents)
    if context:
        broad_instruction = (
            "This is a broad question. Before answering, scan every context chunk "
            "for relevant category members, including items mentioned indirectly.\n\n"
            if retrieval_mode == "broad"
            else ""
        )
        content = (
            f"{broad_instruction}Document context:\n{context}\n\nQuestion:\n{question}"
        )
    else:
        content = question
    return [
        *(message.model_dump() for message in history),
        {"role": "user", "content": content},
    ]


def get_system_prompt() -> str:
    username = config.GITHUB_USERNAME
    return SYSTEM_PROMPT.format(github_username=username)
