from __future__ import annotations

from typing import Any, Protocol

from .mock import MockBattleAdapter


class BattleAdapter(Protocol):
    name: str

    def evaluate(self, card: Any) -> dict[str, Any]:
        """Return a battle evaluation payload for an approved card."""


def build_adapter(name: str | None = None) -> BattleAdapter:
    adapter_name = (name or "mock").strip().lower()
    if adapter_name in {"mock", "default"}:
        return MockBattleAdapter()
    return MockBattleAdapter()
