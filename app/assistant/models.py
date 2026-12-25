from functools import lru_cache

from langchain_google_genai import ChatGoogleGenerativeAI

from app.assistant.types import AgentConfigurationError
from app.core import config


@lru_cache
def _create_model(name: str) -> ChatGoogleGenerativeAI:
    if not config.GEMINI_API_KEY:
        raise AgentConfigurationError("Set GEMINI_API_KEY in .env to enable chat.")
    return ChatGoogleGenerativeAI(
        model=name,
        api_key=config.GEMINI_API_KEY,
        max_retries=1,
    )


def get_model() -> ChatGoogleGenerativeAI:
    return _create_model(config.GEMINI_MODEL)


def get_router_model() -> ChatGoogleGenerativeAI:
    return _create_model(config.GEMINI_ROUTER_MODEL)
