from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .base import BattleAdapter, EvaluationCriteria, EvaluationRequest, EvaluationResult
from .deepseek import DeepSeekBattleAdapter
from .kimi import KimiBattleAdapter
from .mock import MockBattleAdapter
from .qwen import QwenBattleAdapter


@dataclass(frozen=True)
class BattleRuntimeConfig:
    enabled_adapters: list[str] = field(default_factory=lambda: ["kimi", "deepseek", "qwen"])
    model_names: dict[str, str] = field(
        default_factory=lambda: {
            "kimi": "kimi-k2",
            "deepseek": "deepseek-chat",
            "qwen": "qwen-plus",
            "mock": "mock",
        }
    )
    timeout_seconds: int = 30
    fallback_policy: dict[str, str] = field(default_factory=lambda: {"mode": "mock", "on_error": "continue"})


def _normalize_name(name: str | None) -> str:
    return (name or "mock").strip().lower()


def build_adapter(name: str | None = None, settings: BattleRuntimeConfig | None = None) -> BattleAdapter:
    settings = settings or BattleRuntimeConfig()
    adapter_name = _normalize_name(name)
    model_name = settings.model_names.get(adapter_name, adapter_name)
    if adapter_name == "kimi":
        return KimiBattleAdapter(model_name=model_name)
    if adapter_name == "deepseek":
        return DeepSeekBattleAdapter(model_name=model_name)
    if adapter_name == "qwen":
        return QwenBattleAdapter(model_name=model_name)
    return MockBattleAdapter(model_name=model_name)


def build_adapter_chain(settings: BattleRuntimeConfig | None = None) -> list[BattleAdapter]:
    settings = settings or BattleRuntimeConfig()
    adapters = [build_adapter(name, settings=settings) for name in settings.enabled_adapters]
    if settings.fallback_policy.get("mode", "mock") == "mock":
        adapters.append(build_adapter("mock", settings=settings))
    return adapters


def adapter_names() -> list[str]:
    return ["mock", "kimi", "deepseek", "qwen"]
