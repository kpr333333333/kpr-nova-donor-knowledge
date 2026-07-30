from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class SchedulePlan:
    mode: str
    status: str
    payload: dict[str, Any]


class RuntimeScheduler:
    def manual_run(self, runner: Any) -> dict[str, Any]:
        result = runner.run()
        return {
            "mode": "manual_run",
            "status": "completed",
            "result": result,
        }

    def future_scheduled_run(self, *, scheduled_for: str | None = None, metadata: Mapping[str, Any] | None = None) -> SchedulePlan:
        payload = {
            "scheduled_for": scheduled_for,
            "metadata": dict(metadata or {}),
        }
        return SchedulePlan(mode="future_scheduled_run", status="planned", payload=payload)
