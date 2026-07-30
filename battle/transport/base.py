from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


UTC = timezone.utc


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class TransportError(RuntimeError):
    """Base transport failure."""


class TransportTimeoutError(TransportError):
    """Raised when a transport request times out."""


class TransportUnavailableError(TransportError):
    """Raised when Chat2API is unavailable or returns a fatal transport error."""


@dataclass(frozen=True)
class TransportHealth:
    ok: bool
    checked_at: str
    status: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Chat2APITransportConfig:
    base_url: str = "http://127.0.0.1:8080/v1"
    api_key: str | None = None
    timeout_seconds: int = 30
    user_agent: str = "kpr-nova-donor-battle-transport-v1"
    max_output_tokens: int = 128
    temperature: float = 0.0
    top_p: float = 1.0


@dataclass(frozen=True)
class BattleTransportRequest:
    model: str
    messages: list[dict[str, Any]]
    request_id: str = ""
    max_output_tokens: int = 128
    temperature: float = 0.0
    top_p: float = 1.0
    timeout_seconds: int = 30
    metadata: dict[str, Any] = field(default_factory=dict)


def _sanitize_headers(headers: Mapping[str, Any] | None) -> dict[str, str]:
    sanitized: dict[str, str] = {}
    for key, value in dict(headers or {}).items():
        lowered = str(key).lower()
        if lowered in {"authorization", "proxy-authorization", "x-api-key", "api-key"}:
            continue
        sanitized[str(key)] = str(value)
    return sanitized


def _extract_text_from_chat_response(payload: Mapping[str, Any]) -> str:
    choices = payload.get("choices", [])
    if not isinstance(choices, list) or not choices:
        return ""
    first = choices[0]
    if not isinstance(first, Mapping):
        return ""
    message = first.get("message", {})
    if isinstance(message, Mapping):
        content = message.get("content", "")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, Mapping):
                    text = item.get("text")
                    if isinstance(text, str):
                        parts.append(text)
                elif isinstance(item, str):
                    parts.append(item)
            return "".join(parts)
    content = first.get("text", "")
    return content if isinstance(content, str) else ""


def _extract_models(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    models = payload.get("data", [])
    if not isinstance(models, list):
        return []
    normalized: list[dict[str, Any]] = []
    for item in models:
        if isinstance(item, Mapping):
            normalized.append(
                {
                    "id": str(item.get("id", "")),
                    "object": str(item.get("object", "")),
                    "owned_by": str(item.get("owned_by", "")),
                    "created": item.get("created", None),
                }
            )
    return normalized


def _classify_error(error: Exception) -> TransportError:
    if isinstance(error, HTTPError):
        if error.code in {408, 429, 500, 502, 503, 504}:
            return TransportUnavailableError(f"Chat2API unavailable: HTTP {error.code}")
        return TransportError(f"Chat2API request failed: HTTP {error.code}")
    if isinstance(error, TimeoutError):
        return TransportTimeoutError("Chat2API request timed out")
    if isinstance(error, URLError):
        reason = getattr(error, "reason", None)
        reason_text = str(reason).lower()
        if isinstance(reason, TimeoutError) or "timed out" in reason_text or "timeout" in reason_text:
            return TransportTimeoutError("Chat2API request timed out")
        return TransportUnavailableError(f"Chat2API unavailable: {reason}")
    return TransportError(str(error))


class OpenAICompatibleClient:
    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: int = 30,
        api_key: str | None = None,
        opener: Callable[..., Any] | None = None,
        user_agent: str = "kpr-nova-donor-battle-transport-v1",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.api_key = api_key
        self.opener = opener or urlopen
        self.user_agent = user_agent

    def _request_json(self, method: str, path: str, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        headers = {
            "Accept": "application/json",
            "User-Agent": self.user_agent,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        body = None
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"

        request = Request(f"{self.base_url}{path}", data=body, headers=headers, method=method)
        try:
            with self.opener(request, timeout=self.timeout_seconds) as response:  # type: ignore[misc]
                raw = response.read().decode("utf-8", errors="replace")
                status_code = int(getattr(response, "status", getattr(response, "code", 200)))
                response_headers = _sanitize_headers(dict(getattr(response, "headers", {}) or {}))
        except Exception as exc:  # pragma: no cover - mapped in tests
            raise _classify_error(exc) from exc

        if not raw:
            payload_data: dict[str, Any] = {}
        else:
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise TransportError("Chat2API response must be valid JSON") from exc
            if not isinstance(parsed, dict):
                raise TransportError("Chat2API response must be a JSON object")
            payload_data = parsed

        payload_data["status_code"] = status_code
        payload_data["response_headers"] = response_headers
        return payload_data

    def health_check(self) -> dict[str, Any]:
        models = self.list_models()
        ok = models["ok"]
        return {
            "ok": ok,
            "status": "healthy" if ok else "unhealthy",
            "checked_at": utc_now(),
            "details": {
                "base_url": self.base_url,
                "timeout_seconds": self.timeout_seconds,
                "model_count": models.get("model_count", 0),
            },
        }

    def list_models(self) -> dict[str, Any]:
        payload = self._request_json("GET", "/models")
        return normalize_response(
            payload,
            response_type="models",
            request_model="",
            checked_at=utc_now(),
        )

    def send_chat_completion(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self._request_json("POST", "/chat/completions", payload)


def normalize_response(
    payload: Mapping[str, Any],
    *,
    response_type: str,
    request_model: str,
    checked_at: str | None = None,
    request_id: str = "",
) -> dict[str, Any]:
    checked_at = checked_at or utc_now()
    status_code = int(payload.get("status_code", 200) or 200)
    response_headers = _sanitize_headers(payload.get("response_headers", {}))
    base = {
        "checked_at": checked_at,
        "request_id": request_id,
        "request_model": request_model,
        "status_code": status_code,
        "response_headers": response_headers,
    }

    if response_type == "models":
        models = _extract_models(payload)
        return {
            **base,
            "ok": status_code < 400,
            "status": "ok" if status_code < 400 else "unavailable",
            "response_type": "models",
            "model_count": len(models),
            "models": models,
        }

    content = _extract_text_from_chat_response(payload)
    choices = payload.get("choices", [])
    choice_count = len(choices) if isinstance(choices, list) else 0
    finish_reason = ""
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, Mapping):
            finish_reason = str(first.get("finish_reason", ""))
    return {
        **base,
        "ok": status_code < 400 and not payload.get("error"),
        "status": "ok" if status_code < 400 and not payload.get("error") else "error",
        "response_type": "chat_completion",
        "model": str(payload.get("model", request_model) or request_model),
        "response_id": str(payload.get("id", "")),
        "choices_count": choice_count,
        "finish_reason": finish_reason,
        "content": content,
        "usage": dict(payload.get("usage", {})) if isinstance(payload.get("usage", {}), Mapping) else {},
        "sanitized": True,
    }
