from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


UTC = timezone.utc


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=str(path.parent), suffix=".tmp") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        temp_name = handle.name
    Path(temp_name).replace(path)


def _normalize_steps(steps: Iterable[Any]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for step in steps:
        if isinstance(step, Mapping):
            normalized.append(
                {
                    "stage": str(step.get("stage", "")),
                    "status": str(step.get("status", "")),
                    "timestamp": str(step.get("timestamp", "")),
                    "details": dict(step.get("details", {})) if isinstance(step.get("details", {}), Mapping) else {},
                }
            )
        else:
            normalized.append({"stage": str(step), "status": "complete", "timestamp": "", "details": {}})
    return normalized


@dataclass
class RuntimeState:
    schema_version: int = 1
    pipeline_status: str = "idle"
    current_stage: str = ""
    executed_steps: list[dict[str, Any]] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    timestamp: str = ""
    recovery_point: str = ""
    history: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "pipeline_status": self.pipeline_status,
            "current_stage": self.current_stage,
            "executed_steps": list(self.executed_steps),
            "errors": list(self.errors),
            "timestamp": self.timestamp,
            "recovery_point": self.recovery_point,
            "history": dict(self.history),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RuntimeState":
        return cls(
            schema_version=int(data.get("schema_version", 1)),
            pipeline_status=str(data.get("pipeline_status", "idle")),
            current_stage=str(data.get("current_stage", "")),
            executed_steps=_normalize_steps(data.get("executed_steps", [])),
            errors=[dict(error) for error in data.get("errors", []) if isinstance(error, Mapping)],
            timestamp=str(data.get("timestamp", "")),
            recovery_point=str(data.get("recovery_point", "")),
            history=dict(data.get("history", {})) if isinstance(data.get("history", {}), Mapping) else {},
        )


class RuntimeStateStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> RuntimeState:
        if not self.path.exists():
            return RuntimeState()
        payload = json.loads(self.path.read_text(encoding="utf-8", errors="replace"))
        if not isinstance(payload, Mapping):
            raise ValueError("runtime state must be a JSON object")
        return RuntimeState.from_dict(payload)

    def save(self, state: RuntimeState) -> None:
        state.timestamp = state.timestamp or utc_now()
        atomic_write_json(self.path, state.to_dict())

    def save_stage(
        self,
        state: RuntimeState,
        *,
        stage: str,
        status: str,
        details: Mapping[str, Any] | None = None,
        recovery_point: str = "",
    ) -> RuntimeState:
        next_state = RuntimeState.from_dict(state.to_dict())
        next_state.current_stage = stage
        next_state.pipeline_status = status
        next_state.recovery_point = recovery_point
        next_state.timestamp = utc_now()
        next_state.executed_steps.append(
            {
                "stage": stage,
                "status": status,
                "timestamp": next_state.timestamp,
                "details": dict(details or {}),
            }
        )
        self.save(next_state)
        return next_state

    def record_error(self, state: RuntimeState, *, stage: str, message: str, details: Mapping[str, Any] | None = None) -> RuntimeState:
        next_state = RuntimeState.from_dict(state.to_dict())
        next_state.errors.append(
            {
                "stage": stage,
                "message": message,
                "timestamp": utc_now(),
                "details": dict(details or {}),
            }
        )
        next_state.pipeline_status = "error"
        next_state.current_stage = stage
        next_state.timestamp = utc_now()
        self.save(next_state)
        return next_state
