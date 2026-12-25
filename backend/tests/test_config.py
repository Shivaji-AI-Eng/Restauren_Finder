from pathlib import Path

import pytest

from app.core.config import get_settings

BACKEND_ROOT = Path(__file__).resolve().parents[1]
ENV_KEYS = (
    "LLM_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_TIMEOUT_SECONDS",
    "CATALOG_PATH",
    "CANDIDATE_LIMIT",
    "RESULT_LIMIT",
    "CORS_ORIGINS",
    "ADMIN_TOKEN",
)


@pytest.fixture(autouse=True)
def clear_settings(monkeypatch):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr("app.core.config.load_dotenv", lambda path=None: None)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_defaults_when_env_is_unset():
    settings = get_settings()
    assert settings.llm_api_key == ""
    assert settings.llm_configured is False
    assert settings.llm_base_url == "https://api.groq.com/openai/v1"
    assert settings.llm_model == "openai/gpt-oss-20b"
    assert settings.llm_timeout_seconds == 20
    assert settings.catalog_path == "data/catalog.parquet"
    assert settings.candidate_limit == 20
    assert settings.result_limit == 5
    assert settings.cors_origin_list == []
    assert settings.admin_token == ""


def test_empty_api_key_is_valid(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    assert get_settings().llm_configured is False


def test_whitespace_api_key_is_not_configured(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "   ")
    get_settings.cache_clear()
    assert get_settings().llm_configured is False


def test_cors_origins_are_trimmed(monkeypatch):
    monkeypatch.setenv(
        "CORS_ORIGINS",
        "http://localhost:5173, http://127.0.0.1:5173",
    )
    get_settings.cache_clear()
    assert get_settings().cors_origin_list == [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]


@pytest.mark.parametrize("name", ["LLM_TIMEOUT_SECONDS", "CANDIDATE_LIMIT", "RESULT_LIMIT"])
@pytest.mark.parametrize("raw", ["0", "-1", "abc", "1.5"])
def test_invalid_positive_ints_fail(monkeypatch, name, raw):
    monkeypatch.setenv(name, raw)
    get_settings.cache_clear()
    with pytest.raises(ValueError):
        get_settings()


def test_example_env_has_no_secrets():
    text = (BACKEND_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "sk-" not in text
    values = {}
    for line in text.splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    assert values["LLM_API_KEY"] == ""
    assert values["ADMIN_TOKEN"] == ""
    assert values["LLM_BASE_URL"] == "https://api.groq.com/openai/v1"
    assert values["LLM_MODEL"] == "openai/gpt-oss-20b"
    assert values["LLM_TIMEOUT_SECONDS"] == "20"
    assert values["CATALOG_PATH"] == "data/catalog.parquet"
    assert values["CANDIDATE_LIMIT"] == "20"
    assert values["RESULT_LIMIT"] == "5"
