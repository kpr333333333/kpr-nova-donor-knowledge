from __future__ import annotations

import json
import os
import socket
from dataclasses import dataclass
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .base import ProviderBase, ProviderHealth, utc_now


DEFAULT_PROVIDER_NAME = "google-ai-studio"
DEFAULT_MODEL_ID = "gemini-3.6-flash"
DEFAULT_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/interactions"
DEFAULT_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class GoogleAIStudioConfig:
    enabled: bool = True
    model: str = DEFAULT_MODEL_ID
    endpoint: str = DEFAULT_ENDPOINT
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any] | None) -> "GoogleAIStudioConfig":
        mapping = dict(data or {})
        timeout_value = mapping.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS)
        try:
            timeout_seconds = int(timeout_value)
        except (TypeError, ValueError) as exc:
            raise ValueError("timeout_seconds must be an integer") from exc
        return cls(
            enabled=bool(mapping.get("enabled", True)),
            model=str(mapping.get("model", DEFAULT_MODEL_ID)).strip() or DEFAULT_MODEL_ID,
            endpoint=str(mapping.get("endpoint", DEFAULT_ENDPOINT)).strip() or DEFAULT_ENDPOINT,
            timeout_seconds=timeout_seconds,
        )

    @classmethod
    def from_runtime_config(cls, runtime_config: Any) -> "GoogleAIStudioConfig":
        return cls(
            enabled=bool(getattr(runtime_config, "provider_enabled", True)),
            model=str(getattr(runtime_config, "provider_model", DEFAULT_MODEL_ID)).strip() or DEFAULT_MODEL_ID,
            endpoint=str(getattr(runtime_config, "provider_endpoint", DEFAULT_ENDPOINT)).strip() or DEFAULT_ENDPOINT,
            timeout_seconds=int(getattr(runtime_config, "provider_timeout_seconds", DEFAULT_TIMEOUT_SECONDS)),
        )


class GoogleAIStudioError(RuntimeError):
    error_type = "google_ai_studio_error"

    def __init__(
        self,
        message: str,
        *,
        model_id: str = DEFAULT_MODEL_ID,
        response_received: bool = False,
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.model_id = model_id
        self.response_received = response_received
        self.http_status = http_status

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "provider": DEFAULT_PROVIDER_NAME,
            "model_id": self.model_id,
            "status": "failed",
            "response_received": self.response_received,
            "error_type": self.error_type,
            "message": str(self),
        }
        if self.http_status is not None:
            payload["http_status"] = self.http_status
        return payload


class GoogleAIStudioMissingKeyError(GoogleAIStudioError):
    error_type = "missing_api_key"


class GoogleAIStudioTimeoutError(GoogleAIStudioError):
    error_type = "timeout"


class GoogleAIStudioHTTPError(GoogleAIStudioError):
    error_type = "http_error"


class GoogleAIStudioMalformedResponseError(GoogleAIStudioError):
    error_type = "malformed_response"


class GoogleAIStudioMissingStatusError(GoogleAIStudioMalformedResponseError):
    error_type = "missing_status"


class GoogleAIStudioMissingOutputError(GoogleAIStudioMalformedResponseError):
    error_type = "missing_output"


class GoogleAIStudioNonCompletedStatusError(GoogleAIStudioError):
    error_type = "non_completed_status"


def _coerce_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, Mapping):
        for key in ("text", "response_text", "output_text", "message", "generated_text"):
            text = _coerce_text(value.get(key))
            if text:
                return text
        if isinstance(value.get("parts"), list):
            for part in value["parts"]:
                text = _coerce_text(part)
                if text:
                    return text
        if isinstance(value.get("content"), (Mapping, list, str)):
            text = _coerce_text(value.get("content"))
            if text:
                return text
        if isinstance(value.get("response"), (Mapping, list, str)):
            text = _coerce_text(value.get("response"))
            if text:
                return text
        if isinstance(value.get("output"), (Mapping, list, str)):
            text = _coerce_text(value.get("output"))
            if text:
                return text
        if isinstance(value.get("candidates"), list):
            for candidate in value["candidates"]:
                text = _coerce_text(candidate)
                if text:
                    return text
    if isinstance(value, list):
        for item in value:
            text = _coerce_text(item)
            if text:
                return text
    return ""


def _extract_model_output_text(payload: Mapping[str, Any]) -> str:
    steps = payload.get("steps")
    if isinstance(steps, list):
        for step in steps:
            if not isinstance(step, Mapping):
                continue
            if str(step.get("type", "")).strip().lower() != "model_output":
                continue
            text = _coerce_text(step.get("content"))
            if text:
                return text
            text = _coerce_text(step.get("text"))
            if text:
                return text
    return ""


def _is_timeout_error(exc: BaseException) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    if isinstance(exc, socket.timeout):
        return True
    if isinstance(exc, URLError):
        reason = getattr(exc, "reason", None)
        return isinstance(reason, (TimeoutError, socket.timeout)) or "timed out" in str(reason).lower()
    return False


class GoogleAIStudioProvider(ProviderBase):
    provider_name = DEFAULT_PROVIDER_NAME

    def __init__(
        self,
        config: GoogleAIStudioConfig | None = None,
        *,
        env: Mapping[str, str] | None = None,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self.config = config or GoogleAIStudioConfig()
        self.env = env if env is not None else os.environ
        self.opener = opener or urlopen

    @classmethod
    def from_runtime_config(
        cls,
        runtime_config: Any,
        *,
        env: Mapping[str, str] | None = None,
        opener: Callable[..., Any] | None = None,
    ) -> "GoogleAIStudioProvider":
        return cls(GoogleAIStudioConfig.from_runtime_config(runtime_config), env=env, opener=opener)

    def _read_api_key(self) -> str:
        api_key = str(self.env.get("GEMINI_API_KEY", "")).strip()
        if not api_key:
            raise GoogleAIStudioMissingKeyError("GEMINI_API_KEY unavailable", model_id=self.config.model)
        return api_key

    def health_check(self) -> ProviderHealth:
        api_key = str(self.env.get("GEMINI_API_KEY", "")).strip()
        return ProviderHealth(
            provider_name=self.provider_name,
            ok=bool(self.config.enabled and api_key),
            checked_at=utc_now(),
            details={
                "enabled": self.config.enabled,
                "model": self.config.model,
                "endpoint": self.config.endpoint,
                "timeout_seconds": self.config.timeout_seconds,
                "api_key_available": bool(api_key),
            },
        )

    def _build_request(self, prompt: str, api_key: str) -> Request:
        body = json.dumps({"model": self.config.model, "input": prompt}, ensure_ascii=False).encode("utf-8")
        request = Request(
            self.config.endpoint,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
        )
        return request

    def _perform_request(self, request: Request) -> str:
        try:
            with self.opener(request, timeout=self.config.timeout_seconds) as response:  # type: ignore[misc]
                payload = response.read().decode("utf-8", errors="replace")
                return payload
        except HTTPError as exc:
            try:
                exc_body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                exc_body = ""
            raise GoogleAIStudioHTTPError(
                f"Gemini request failed with HTTP {exc.code}",
                model_id=self.config.model,
                response_received=True,
                http_status=exc.code,
            ) from exc
        except (TimeoutError, socket.timeout, URLError) as exc:
            if _is_timeout_error(exc):
                raise GoogleAIStudioTimeoutError(
                    "Gemini request timed out",
                    model_id=self.config.model,
                ) from exc
            raise GoogleAIStudioHTTPError(
                f"Gemini request failed: {exc}",
                model_id=self.config.model,
                response_received=False,
            ) from exc

    def normalize_response(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise GoogleAIStudioMalformedResponseError(
                "Gemini response was not a JSON object",
                model_id=self.config.model,
                response_received=True,
            )

        raw_status = payload.get("status")
        if raw_status is None or str(raw_status).strip() == "":
            raise GoogleAIStudioMissingStatusError(
                "Gemini response missing status",
                model_id=self.config.model,
                response_received=True,
            )

        status = str(raw_status).strip().lower()
        if status != "completed":
            raise GoogleAIStudioNonCompletedStatusError(
                f"Gemini response status is {status}",
                model_id=self.config.model,
                response_received=True,
            )

        text = _extract_model_output_text(payload)
        if not text:
            text = _coerce_text(payload)
        if not text:
            raise GoogleAIStudioMissingOutputError(
                "Gemini response missing model output text",
                model_id=self.config.model,
                response_received=True,
            )

        return {
            "provider": self.provider_name,
            "model_id": self.config.model,
            "status": "completed",
            "response_received": True,
            "text": text,
        }

    def invoke(self, prompt: str) -> dict[str, Any]:
        api_key = self._read_api_key()
        request = self._build_request(prompt, api_key)
        raw_payload = self._perform_request(request)
        try:
            payload = json.loads(raw_payload)
        except json.JSONDecodeError as exc:
            raise GoogleAIStudioMalformedResponseError(
                "Gemini response was not valid JSON",
                model_id=self.config.model,
                response_received=True,
            ) from exc
        return self.normalize_response(payload)

    def execute(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        prompt = str(payload.get("input") or payload.get("prompt") or "").strip()
        if not prompt:
            raise GoogleAIStudioMalformedResponseError(
                "Gemini prompt unavailable",
                model_id=self.config.model,
                response_received=False,
            )
        return self.invoke(prompt)
