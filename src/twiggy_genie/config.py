from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite+aiosqlite:///./twiggy.db"
    public_url: str = "http://127.0.0.1:8000"
    data_dir: Path = Path(__file__).resolve().parents[2] / "data"
    web_dir: Path = Path(__file__).resolve().parents[2] / "web" / "dist"
    cookie_secure: bool = False
    sim_step_seconds: float = 30
    clock_override: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.6-flash"


@lru_cache
def get_settings() -> Settings:
    return Settings()
