from __future__ import annotations

from dataclasses import replace
from typing import Any, Mapping

from .base import (
    BattleTransportRequest,
    Chat2APITransportConfig,
    OpenAICompatibleClient,
    TransportHealth,
    TransportTimeoutError,
    TransportUnavailableError,
    normalize_response,
    utc_now,
)


def _build_client(
    *,
    config: Chat2APITransportConfig | None = None,
    client: OpenAICompatibleClient | None = None,
) -> OpenAICompatibleClient:
    if client is not None:
        return client
    config = config or Chat2APITransportConfig()
    return OpenAICompatibleClient(
        base_url=config.base_url,
        timeout_seconds=config.timeout_seconds,
        api_key=config.api_key,
        user_agent=config.user_agent,
    )


def health_check(
    *,
    config: Chat2APITransportConfig | None = None,
    client: OpenAICompatibleClient | None = None,
) -> dict[str, Any]:
    transport = _build_client(config=config, client=client)
    models = transport.list_models()
    return {
        "ok": models["ok"],
        "status": "healthy" if models["ok"] else "unhealthy",
        "checked_at": utc_now(),
        "details": {
            "base_url": transport.base_url,
            "timeout_seconds": transport.timeout_seconds,
            "model_count": models.get("model_count", 0),
            "response_type": models.get("response_type", "models"),
        },
    }


def list_models(
    *,
    config: Chat2APITransportConfig | None = None,
    client: OpenAICompatibleClient | None = None,
) -> dict[str, Any]:
    transport = _build_client(config=config, client=client)
    return transport.list_models()


def send_battle_request(
    request: BattleTransportRequest,
    *,
    config: Chat2APITransportConfig | None = None,
    client: OpenAICompatibleClient | None = None,
) -> dict[str, Any]:
    if client is None:
        if config is None:
            config = Chat2APITransportConfig(timeout_seconds=request.timeout_seconds)
        elif request.timeout_seconds and request.timeout_seconds != config.timeout_seconds:
            config = replace(config, timeout_seconds=request.timeout_seconds)
    transport = _build_client(config=config, client=client)
    payload = {
        "model": request.model,
        "messages": request.messages,
        "temperature": request.temperature,
        "top_p": request.top_p,
        "max_tokens": request.max_output_tokens,
        "stream": False,
    }
    raw = transport.send_chat_completion(payload)
    normalized = normalize_response(
        raw,
        response_type="chat",
        request_model=request.model,
        checked_at=utc_now(),
        request_id=request.request_id,
    )
    normalized["request"] = {
        "model": request.model,
        "request_id": request.request_id,
        "message_count": len(request.messages),
        "max_output_tokens": request.max_output_tokens,
        "timeout_seconds": request.timeout_seconds,
        "metadata": dict(request.metadata),
    }
    return normalized
