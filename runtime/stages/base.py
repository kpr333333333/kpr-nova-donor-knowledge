from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ..config import RuntimeConfig
    from ..state import RuntimeState


UTC = timezone.utc


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class StageHealth:
    stage_name: str
    ok: bool
    checked_at: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StageExecutionContext:
    repo_root: Path
    runtime_config: "RuntimeConfig"
    state: "RuntimeState"
    stage_name: str
    stage_index: int
    mode: str
    workdir: Path
    timeout_seconds: int
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StageResult:
    stage_name: str
    status: str
    started_at: str
    finished_at: str
    recovery_point: str
    details: dict[str, Any] = field(default_factory=dict)
    message: str = ""
    verdict: str = ""
    available: bool = True
    error: str = ""

    def to_state_step(self) -> dict[str, Any]:
        return {
            "stage": self.stage_name,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "timestamp": self.finished_at,
            "recovery_point": self.recovery_point,
            "details": dict(self.details),
            "message": self.message,
            "verdict": self.verdict,
            "available": self.available,
            "error": self.error,
        }


class StageAdapter(ABC):
    stage_name: str = "stage"

    @property
    def name(self) -> str:
        return self.stage_name

    def health_check(self, context: StageExecutionContext | None = None) -> StageHealth:
        return StageHealth(
            stage_name=self.stage_name,
            ok=True,
            checked_at=utc_now(),
            details={
                "mode": getattr(context, "mode", "real"),
                "status": "available",
            },
        )

    @abstractmethod
    def execute(self, context: StageExecutionContext) -> StageResult:
        raise NotImplementedError
