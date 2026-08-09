from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

from app.custom_types import Settings

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
