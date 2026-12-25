"""Groq chat client behind a small complete() interface."""

from __future__ import annotations

import logging
from typing import Protocol

from openai import APIStatusError, APITimeoutError, OpenAI

from app.core.config import Settings, get_settings
from app.domain.prompt import RESPONSE_SCHEMA

logger = logging.getLogger(__name__)

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MODEL = "openai/gpt-oss-20b"


class LLMError(Exception):
    """The model call failed. The caller should use the deterministic fallback."""


class LLMClient(Protocol):
    def complete(self, messages: list[dict[str, str]]) -> str:
        ...


class GroqClient:
    def __init__(self, settings: Settings | None = None):
        self._settings = settings or get_settings()
        self._client = OpenAI(
            api_key=self._settings.llm_api_key,
            base_url=self._settings.llm_base_url or GROQ_BASE_URL,
            timeout=self._settings.llm_timeout_seconds,
        )

    def complete(self, messages: list[dict[str, str]]) -> str:
        model = self._settings.llm_model or DEFAULT_MODEL
        logger.debug("Calling Groq model %s", model)
        try:
            return self._complete_with_format(
                messages,
                model,
                {"type": "json_schema", "json_schema": RESPONSE_SCHEMA},
            )
        except APIStatusError as exc:
            if exc.status_code == 400:
                logger.debug("Groq rejected json_schema; retrying with json_object")
                try:
                    return self._complete_with_format(messages, model, {"type": "json_object"})
                except Exception as retry_exc:
                    raise LLMError("Groq call failed") from retry_exc
            raise LLMError("Groq call failed") from exc
        except APITimeoutError as exc:
            raise LLMError("Groq call timed out") from exc
        except LLMError:
            raise
        except Exception as exc:
            raise LLMError("Groq call failed") from exc

    def _complete_with_format(
        self,
        messages: list[dict[str, str]],
        model: str,
        response_format: dict,
    ) -> str:
        response = self._client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.2,
            response_format=response_format,
        )
        content = response.choices[0].message.content
        if not content:
            raise LLMError("Groq returned an empty response")
        return content


def client_from_settings(settings: Settings | None = None) -> GroqClient | None:
    current = settings or get_settings()
    if not current.llm_configured:
        return None
    return GroqClient(current)
