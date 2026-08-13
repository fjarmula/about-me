from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from app.custom_types import ChatMessage, RouteDecision
from app.core import config

ROUTER_PROMPT = (config.PROJECT_ROOT / "prompts" / "ROUTER_PROMPT.md").read_text(
    encoding="utf-8"
)


def recent_context(history: list[ChatMessage]) -> str:
    return "\n".join(
        f"{item.role}: {item.content[:1_000]}" for item in history[-4:]
    )


async def classify_question(
    model: ChatGoogleGenerativeAI,
    message: str,
    history: list[ChatMessage],
) -> RouteDecision:
    context = recent_context(history)
    question = f"Recent context:\n{context}\n\nQuestion:\n{message}" if context else message
    router = model.with_structured_output(RouteDecision)
    return await router.ainvoke(
        [SystemMessage(ROUTER_PROMPT), HumanMessage(question)]
    )
