from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from .config import RuntimeConfig, build_default_runtime_config
from .logger import RuntimeLogger, create_runtime_logger
from .state import RuntimeState, RuntimeStateStore, utc_now


StageHandler = Callable[[RuntimeState, str], dict[str, Any]]


def _mock_stage_handler(state: RuntimeState, stage: str) -> dict[str, Any]:
    return {
        "stage": stage,
        "status": "ok",
        "completed_at": utc_now(),
        "recovery_point": "",
        "details": {
            "mode": "mock",
            "previous_stage": state.current_stage,
        },
    }


@dataclass
class RuntimeRunner:
    config: RuntimeConfig
    state_store: RuntimeStateStore
    runtime_logger: RuntimeLogger
    stage_handlers: dict[str, StageHandler] = field(default_factory=dict)

    @classmethod
    def from_repo_root(cls, repo_root: Path) -> "RuntimeRunner":
        config = build_default_runtime_config(repo_root)
        return cls(
            config=config,
            state_store=RuntimeStateStore(config.state_path),
            runtime_logger=create_runtime_logger(config.log_dir),
        )

    def load_state(self) -> RuntimeState:
        return self.state_store.load()

    def pipeline_status(self) -> str:
        return self.load_state().pipeline_status

    def _starting_index(self, state: RuntimeState) -> int:
        if state.recovery_point:
            try:
                return self.config.stage_index(state.recovery_point)
            except ValueError:
                return 0
        if state.current_stage:
            try:
                return min(self.config.stage_index(state.current_stage) + 1, len(self.config.pipeline_stages))
            except ValueError:
                return 0
        return 0

    def _handler_for(self, stage: str) -> StageHandler:
        return self.stage_handlers.get(stage, _mock_stage_handler)

    def _stage_recovery_point(self, current_index: int) -> str:
        if current_index + 1 < len(self.config.pipeline_stages):
            return self.config.pipeline_stages[current_index + 1]
        return "complete"

    def run(self) -> dict[str, Any]:
        state = self.state_store.load()
        self.runtime_logger.run_started(state=state.to_dict())

        if state.pipeline_status == "complete" and state.recovery_point == "complete":
            self.runtime_logger.run_finished(state=state.to_dict())
            return {
                "status": "complete",
                "pipeline_status": state.pipeline_status,
                "recovery_point": state.recovery_point,
                "executed_steps": list(state.executed_steps),
            }

        start_index = self._starting_index(state)
        current_state = state
        for index, stage in enumerate(self.config.pipeline_stages[start_index:], start=start_index):
            self.runtime_logger.stage_started(stage)
            try:
                result = self._handler_for(stage)(current_state, stage)
                stage_status = str(result.get("status", "ok"))
                recovery_point = str(result.get("recovery_point") or self._stage_recovery_point(index))
                current_state = self.state_store.save_stage(
                    current_state,
                    stage=stage,
                    status=stage_status,
                    details=result.get("details", {}),
                    recovery_point=recovery_point,
                )
                self.runtime_logger.stage_finished(stage, details=result.get("details", {}))
            except Exception as exc:  # pragma: no cover - defensive runtime guard
                current_state = self.state_store.record_error(
                    current_state,
                    stage=stage,
                    message=str(exc),
                    details={"exception_type": exc.__class__.__name__},
                )
                self.runtime_logger.error(stage, str(exc), details={"exception_type": exc.__class__.__name__})
                break

        if current_state.pipeline_status != "error":
            current_state.pipeline_status = "complete"
            current_state.current_stage = self.config.pipeline_stages[-1] if self.config.pipeline_stages else ""
            current_state.recovery_point = "complete"
            current_state.timestamp = utc_now()
            self.state_store.save(current_state)

        self.runtime_logger.run_finished(state=current_state.to_dict())
        return {
            "status": current_state.pipeline_status,
            "recovery_point": current_state.recovery_point,
            "executed_steps": list(current_state.executed_steps),
            "errors": list(current_state.errors),
        }
