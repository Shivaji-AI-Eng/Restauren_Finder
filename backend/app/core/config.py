"""Runtime configuration loaded once from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = BACKEND_ROOT / ".env"
ROOT_ENV_PATH = BACKEND_ROOT.parent / ".env"


def load_dotenv(path: Path | None = None) -> None:
    """Load env files without overriding variables already set in the shell."""
    paths = [path] if path is not None else [ENV_PATH, ROOT_ENV_PATH]
    for env_path in paths:
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if not key or key in os.environ:
                continue
            os.environ[key] = value.strip().strip('"').strip("'")


def _positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer greater than or equal to 1") from exc
    if value < 1:
        raise ValueError(f"{name} must be an integer greater than or equal to 1")
    return value


@dataclass(frozen=True)
class Settings:
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    llm_timeout_seconds: int
    catalog_path: str
    candidate_limit: int
    result_limit: int
    cors_origins: str
    admin_token: str

    @property
    def llm_configured(self) -> bool:
        return bool(self.llm_api_key.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


def _build_settings() -> Settings:
    load_dotenv()
    catalog_path = os.environ.get("CATALOG_PATH", "data/catalog.parquet").strip()
    return Settings(
        llm_api_key=os.environ.get("LLM_API_KEY", ""),
        llm_base_url=os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1"),
        llm_model=os.environ.get("LLM_MODEL", "openai/gpt-oss-20b"),
        llm_timeout_seconds=_positive_int("LLM_TIMEOUT_SECONDS", 20),
        catalog_path=catalog_path or "data/catalog.parquet",
        candidate_limit=_positive_int("CANDIDATE_LIMIT", 20),
        result_limit=_positive_int("RESULT_LIMIT", 5),
        cors_origins=os.environ.get("CORS_ORIGINS", ""),
        admin_token=os.environ.get("ADMIN_TOKEN", ""),
    )


@lru_cache
def get_settings() -> Settings:
    return _build_settings()
