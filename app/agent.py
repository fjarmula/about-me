from functools import lru_cache

from langchain.agents import create_agent
from langchain_google_genai import ChatGoogleGenerativeAI

from app.core.config import settings
from app.custom_types import ChatMessage

SYSTEM_PROMPT = (
    "You are a friendly, concise assistant. Answer clearly and honestly. "
    "If you do not know something, say so rather than guessing."
)


class AgentConfigurationError(RuntimeError):
    """Raised when the chat provider has not been configured."""


@lru_cache
def get_agent():
    if not settings.GEMINI_API_KEY:
        raise AgentConfigurationError(
            "Set GEMINI_API_KEY in your .env file to enable chat."
        )

    model = ChatGoogleGenerativeAI(
        model=settings.GEMINI_MODEL,
        api_key=settings.GEMINI_API_KEY,
        temperature=0.4,
    )
    return create_agent(model, tools=[], system_prompt=SYSTEM_PROMPT)


async def run_agent(message: str, history: list[ChatMessage] | None = None) -> str:
    messages = [
        *(item.model_dump() for item in (history or [])),
        {"role": "user", "content": message},
    ]
    result = await get_agent().ainvoke({"messages": messages})
    response = result["messages"][-1]

    text = response.text.strip()
    if not text:
        raise RuntimeError("The model returned an empty response.")
    return text
