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


def _normalize_history(history: Any) -> dict[str, Any]:
    payload: dict[str, Any] = dict(history or {}) if isinstance(history, Mapping) else {}
    events = payload.get("events", [])
    if isinstance(events, list):
        payload["events"] = [dict(event) for event in events if isinstance(event, Mapping)]
    else:
        payload["events"] = []
    return payload


def _normalize_steps(steps: Iterable[Any]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for step in steps:
        if isinstance(step, Mapping):
            normalized.append(
                {
                    "stage": str(step.get("stage", "")),
                    "status": str(step.get("status", "")),
                    "pipeline_status": str(step.get("pipeline_status", step.get("status", ""))),
                    "started_at": str(step.get("started_at", "")),
                    "finished_at": str(step.get("finished_at", step.get("timestamp", ""))),
                    "timestamp": str(step.get("timestamp", step.get("finished_at", ""))),
                    "recovery_point": str(step.get("recovery_point", "")),
                    "details": dict(step.get("details", {})) if isinstance(step.get("details", {}), Mapping) else {},
                    "message": str(step.get("message", "")),
                    "verdict": str(step.get("verdict", "")),
                    "available": bool(step.get("available", True)),
                    "error": str(step.get("error", "")),
                }
            )
        else:
            normalized.append(
                {
                    "stage": str(step),
                    "status": "complete",
                    "pipeline_status": "complete",
                    "started_at": "",
                    "finished_at": "",
                    "timestamp": "",
                    "recovery_point": "",
                    "details": {},
                    "message": "",
                    "verdict": "",
                    "available": True,
                    "error": "",
                }
            )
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
            history=_normalize_history(data.get("history", {})),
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

    def _copy_state(self, state: RuntimeState) -> RuntimeState:
        return RuntimeState.from_dict(state.to_dict())

    def _append_history_event(self, state: RuntimeState, event: Mapping[str, Any]) -> None:
        state.history.setdefault("events", [])
        if isinstance(state.history["events"], list):
            state.history["events"].append(dict(event))

    def save_stage_started(
        self,
        state: RuntimeState,
        *,
        stage: str,
        details: Mapping[str, Any] | None = None,
        recovery_point: str = "",
    ) -> RuntimeState:
        next_state = self._copy_state(state)
        next_state.current_stage = stage
        next_state.pipeline_status = "running"
        next_state.recovery_point = recovery_point or stage
        next_state.timestamp = utc_now()
        self._append_history_event(
            next_state,
            {
                "event_type": "stage_started",
                "stage": stage,
                "timestamp": next_state.timestamp,
                "recovery_point": next_state.recovery_point,
                "details": dict(details or {}),
            },
        )
        self.save(next_state)
        return next_state

    def save_stage_result(
        self,
        state: RuntimeState,
        *,
        stage: str,
        step_status: str,
        pipeline_status: str,
        details: Mapping[str, Any] | None = None,
        recovery_point: str = "",
        started_at: str = "",
        finished_at: str = "",
        message: str = "",
        verdict: str = "",
        available: bool = True,
        error: str = "",
    ) -> RuntimeState:
        next_state = self._copy_state(state)
        finished_at = finished_at or utc_now()
        started_at = started_at or finished_at
        next_state.current_stage = stage
        next_state.pipeline_status = pipeline_status
        next_state.recovery_point = recovery_point
        next_state.timestamp = finished_at
        next_state.executed_steps.append(
            {
                "stage": stage,
                "status": step_status,
                "pipeline_status": pipeline_status,
                "started_at": started_at,
                "finished_at": finished_at,
                "timestamp": finished_at,
                "recovery_point": recovery_point,
                "details": dict(details or {}),
                "message": message,
                "verdict": verdict,
                "available": available,
                "error": error,
            }
        )
        self._append_history_event(
            next_state,
            {
                "event_type": "stage_finished",
                "stage": stage,
                "status": step_status,
                "pipeline_status": pipeline_status,
                "timestamp": finished_at,
                "recovery_point": recovery_point,
                "details": dict(details or {}),
                "message": message,
                "verdict": verdict,
                "available": available,
                "error": error,
            },
        )
        self.save(next_state)
        return next_state

    def save_stage(
        self,
        state: RuntimeState,
        *,
        stage: str,
        status: str,
        details: Mapping[str, Any] | None = None,
        recovery_point: str = "",
    ) -> RuntimeState:
        return self.save_stage_result(
            state,
            stage=stage,
            step_status=status,
            pipeline_status=status,
            details=details,
            recovery_point=recovery_point,
        )

    def record_error(
        self,
        state: RuntimeState,
        *,
        stage: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        status: str = "failed",
        recovery_point: str = "",
    ) -> RuntimeState:
        next_state = self._copy_state(state)
        timestamp = utc_now()
        next_state.errors.append(
            {
                "stage": stage,
                "message": message,
                "status": status,
                "timestamp": timestamp,
                "details": dict(details or {}),
            }
        )
        next_state.pipeline_status = status
        next_state.current_stage = stage
        next_state.recovery_point = recovery_point or stage
        next_state.timestamp = timestamp
        self._append_history_event(
            next_state,
            {
                "event_type": "stage_error",
                "stage": stage,
                "status": status,
                "timestamp": timestamp,
                "recovery_point": next_state.recovery_point,
                "message": message,
                "details": dict(details or {}),
            },
        )
        self.save(next_state)
        return next_state
