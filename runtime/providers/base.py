from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping


UTC = timezone.utc


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class ProviderHealth:
    provider_name: str
    ok: bool
    checked_at: str
    details: dict[str, Any]


class ProviderBase(ABC):
    provider_name: str = "provider"

    @property
    def name(self) -> str:
        return self.provider_name

    def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider_name=self.provider_name,
            ok=True,
            checked_at=utc_now(),
            details={"status": "placeholder"},
        )

    @abstractmethod
    def execute(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        raise NotImplementedError
