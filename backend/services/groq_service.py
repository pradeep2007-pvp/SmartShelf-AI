"""Reusable Groq Cloud client wrapper with structured JSON output, retries, timeouts, and safe logging."""

import json
import time
from typing import Any, TypeVar

from fastapi import status
from groq import (
    APIConnectionError,
    APIError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    Groq,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

from utils.config import get_settings
from utils.exceptions import AppException
from utils.logging_utils import get_groq_logger, redact_secrets

SchemaT = TypeVar("SchemaT", bound=BaseModel)
logger = get_groq_logger()


def _strip_json_fences(raw_text: str) -> str:
    """Strips optional Markdown code fences around a JSON response."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


class GroqService:
    """Thread-safe reusable service wrapping the official Groq Python SDK."""

    def __init__(self, client: Any | None = None) -> None:
        self._injected_client = client
        self._client: Groq | None = None

    def get_status(self) -> dict[str, Any]:
        """Returns non-sensitive Groq runtime configuration status."""
        settings = get_settings()
        return {
            "provider": "groq",
            "configured": settings.is_groq_configured or self._injected_client is not None,
            "model": settings.groq_model,
            "timeout_seconds": settings.groq_timeout_seconds,
            "max_retries": settings.groq_max_retries,
        }

    def _resolve_client(self) -> Any:
        if self._injected_client is not None:
            return self._injected_client

        settings = get_settings()
        if not settings.is_groq_configured:
            raise AppException(
                message="Groq Cloud API key is not configured. Set GROQ_API_KEY in backend/.env.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="GROQ_NOT_CONFIGURED",
            )

        if self._client is None:
            self._client = Groq(
                api_key=settings.resolved_groq_api_key,
                timeout=settings.groq_timeout_seconds,
                max_retries=settings.groq_max_retries,
            )
        return self._client

    def generate_structured_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        response_model: type[SchemaT],
        model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
        task_name: str = "structured_completion",
    ) -> tuple[SchemaT, dict[str, Any]]:
        """
        Calls Groq Chat Completions with JSON Object mode and validates output against response_model.
        Returns (validated_pydantic_model, call_metadata).
        """
        settings = get_settings()
        selected_model = (model or settings.groq_model).strip()
        client = self._resolve_client()

        started = time.perf_counter()
        logger.info(
            "Groq request started task=%s model=%s timeout=%ss",
            task_name,
            selected_model,
            settings.groq_timeout_seconds,
        )

        try:
            completion = client.chat.completions.create(
                model=selected_model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=temperature,
                max_tokens=max_tokens,
            )
        except APITimeoutError as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
            logger.error(
                "Groq request timed out task=%s model=%s elapsed_ms=%s detail=%s",
                task_name,
                selected_model,
                elapsed_ms,
                redact_secrets(str(exc)),
            )
            raise AppException(
                message="Groq Cloud request timed out. Please retry shortly.",
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                code="GROQ_TIMEOUT",
            ) from exc
        except RateLimitError as exc:
            elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
            logger.warning(
                "Groq rate limit hit task=%s model=%s elapsed_ms=%s detail=%s",
                task_name,
                selected_model,
                elapsed_ms,
                redact_secrets(str(exc)),
            )
            raise AppException(
                message="Groq Cloud rate limit exceeded. Please wait before retrying.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                code="GROQ_RATE_LIMIT",
            ) from exc
        except AuthenticationError as exc:
            logger.error(
                "Groq authentication failed task=%s model=%s",
                task_name,
                selected_model,
            )
            raise AppException(
                message="Groq Cloud authentication failed. Verify GROQ_API_KEY in backend/.env.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="GROQ_AUTH_ERROR",
            ) from exc
        except APIConnectionError as exc:
            logger.error(
                "Groq connection error task=%s model=%s detail=%s",
                task_name,
                selected_model,
                redact_secrets(str(exc)),
            )
            raise AppException(
                message="Unable to reach Groq Cloud API. Check network connectivity.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="GROQ_CONNECTION_ERROR",
            ) from exc
        except APIStatusError as exc:
            logger.error(
                "Groq API status error task=%s model=%s status=%s detail=%s",
                task_name,
                selected_model,
                getattr(exc, "status_code", "unknown"),
                redact_secrets(str(exc)),
            )
            raise AppException(
                message="Groq Cloud returned an upstream error response.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="GROQ_API_ERROR",
            ) from exc
        except APIError as exc:
            logger.error(
                "Groq SDK error task=%s model=%s detail=%s",
                task_name,
                selected_model,
                redact_secrets(str(exc)),
            )
            raise AppException(
                message="Groq Cloud request failed unexpectedly.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="GROQ_API_ERROR",
            ) from exc

        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
        raw_content = ""
        if getattr(completion, "choices", None):
            raw_content = getattr(completion.choices[0].message, "content", "") or ""

        if not raw_content.strip():
            logger.error("Groq returned empty content task=%s model=%s", task_name, selected_model)
            raise AppException(
                message="Groq Cloud returned an empty response.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="GROQ_EMPTY_RESPONSE",
            )

        try:
            parsed_json = json.loads(_strip_json_fences(raw_content))
            validated = response_model.model_validate(parsed_json)
        except (json.JSONDecodeError, ValidationError) as exc:
            logger.error(
                "Groq JSON validation failed task=%s model=%s error=%s",
                task_name,
                selected_model,
                redact_secrets(str(exc)),
            )
            raise AppException(
                message="Groq Cloud returned an invalid structured JSON payload.",
                status_code=status.HTTP_502_BAD_GATEWAY,
                code="GROQ_INVALID_JSON_RESPONSE",
            ) from exc

        usage_obj = getattr(completion, "usage", None)
        usage = {
            "prompt_tokens": int(getattr(usage_obj, "prompt_tokens", 0) or 0),
            "completion_tokens": int(getattr(usage_obj, "completion_tokens", 0) or 0),
            "total_tokens": int(getattr(usage_obj, "total_tokens", 0) or 0),
        }
        logger.info(
            "Groq request succeeded task=%s model=%s elapsed_ms=%s total_tokens=%s",
            task_name,
            selected_model,
            elapsed_ms,
            usage["total_tokens"],
        )

        metadata = {
            "model": selected_model,
            "latency_ms": elapsed_ms,
            "usage": usage,
        }
        return validated, metadata


groq_service = GroqService()
