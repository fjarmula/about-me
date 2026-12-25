from langchain_core.documents import Document

from app.assistant.types import ChatMessage
from app.core import config
from app.sources.types import RetrievalMode


def load_prompt(name: str) -> str:
    return (config.PROJECT_ROOT / "prompts" / name).read_text(encoding="utf-8")


def shared_project_names() -> str:
    return " and ".join(repository.name for repository in config.SHARED_REPOSITORIES)


SYSTEM_PROMPT = load_prompt("SYSTEM_PROMPT.md")
ROUTER_PROMPT = load_prompt("ROUTER_PROMPT.md").format(
    shared_projects=shared_project_names()
)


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
    unavailable: tuple[str, ...] = (),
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
    if unavailable:
        notes = "\n".join(
            f"{name} could not be read just now. Say so briefly if the answer "
            "needs it; do not say that the information does not exist."
            for name in unavailable
        )
        if not context:
            content = f"Question:\n{question}"
        content = f"{notes}\n\n{content}"
    limit = config.HISTORY_ITEM_CHARACTERS
    return [
        *({"role": item.role, "content": item.content[:limit]} for item in history),
        {"role": "user", "content": content},
    ]


def get_system_prompt() -> str:
    shared = "\n".join(
        f"- `{r.owner}/{r.name}`: {r.note}" for r in config.SHARED_REPOSITORIES
    )
    return SYSTEM_PROMPT.format(
        github_username=config.GITHUB_USERNAME, shared_repositories=shared
    )
