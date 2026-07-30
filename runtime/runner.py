from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .config import RuntimeConfig, build_default_runtime_config
from .logger import RuntimeLogger, create_runtime_logger
from .stages import StageAdapter, StageExecutionContext, build_default_stage_adapters
from .state import RuntimeState, RuntimeStateStore, utc_now


def _status_is_complete(status: str) -> bool:
    return status in {"complete", "completed", "done", "success", "ok"}


def _status_is_failure(status: str) -> bool:
    return status in {"failed", "error", "interrupted", "timed_out"}


@dataclass
class RuntimeRunner:
    config: RuntimeConfig
    state_store: RuntimeStateStore
    runtime_logger: RuntimeLogger
    stage_adapters: dict[str, StageAdapter] = field(default_factory=dict)

    @classmethod
    def from_repo_root(cls, repo_root: Path) -> "RuntimeRunner":
        config = build_default_runtime_config(repo_root)
        return cls(
            config=config,
            state_store=RuntimeStateStore(config.state_path),
            runtime_logger=create_runtime_logger(config.log_dir),
            stage_adapters=build_default_stage_adapters(repo_root, config),
        )

    def load_state(self) -> RuntimeState:
        return self.state_store.load()

    def pipeline_status(self) -> str:
        return self.load_state().pipeline_status

    def _starting_index(self, state: RuntimeState) -> int:
        if state.recovery_point:
            try:
                if state.recovery_point == "complete":
                    return len(self.config.pipeline_stages)
                return self.config.stage_index(state.recovery_point)
            except ValueError:
                return 0
        if state.current_stage:
            try:
                return min(self.config.stage_index(state.current_stage) + 1, len(self.config.pipeline_stages))
            except ValueError:
                return 0
        return 0

    def _stage_adapter_for(self, stage: str) -> StageAdapter:
        try:
            return self.stage_adapters[stage]
        except KeyError as exc:
            raise KeyError(f"No stage adapter registered for {stage}") from exc

    def _completed_stages(self, state: RuntimeState) -> set[str]:
        completed: set[str] = set()
        for step in state.executed_steps:
            stage = str(step.get("stage", ""))
            status = str(step.get("status", ""))
            if stage and _status_is_complete(status):
                completed.add(stage)
        return completed

    def _execute_with_timeout(self, adapter: StageAdapter, context: StageExecutionContext) -> Any:
        timeout = max(0, int(context.timeout_seconds))
        if timeout <= 0:
            return adapter.execute(context)
        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(adapter.execute, context)
        try:
            return future.result(timeout=timeout)
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

    def _stage_result_to_summary(self, result: Mapping[str, Any] | None) -> dict[str, Any]:
        return dict(result or {})

    def _finalize_summary(self, state: RuntimeState) -> dict[str, Any]:
        return {
            "status": state.pipeline_status,
            "pipeline_status": state.pipeline_status,
            "recovery_point": state.recovery_point,
            "current_stage": state.current_stage,
            "executed_steps": list(state.executed_steps),
            "errors": list(state.errors),
            "history": dict(state.history),
        }

    def _disabled_stage_status(self, stage: str) -> tuple[str, str]:
        if stage == "battle":
            return "waiting_for_battle", "WARN — BATTLE_NOT_AVAILABLE"
        return "paused", ""

    def _stage_context(self, state: RuntimeState, stage: str, index: int) -> StageExecutionContext:
        mode = self.config.stage_mode(stage)
        return StageExecutionContext(
            repo_root=self.config.repo_root,
            runtime_config=self.config,
            state=state,
            stage_name=stage,
            stage_index=index,
            mode=mode,
            workdir=self.config.stage_workdir(stage),
            timeout_seconds=self.config.stage_timeout_seconds,
            metadata={
                "enabled": self.config.is_stage_enabled(stage),
                "workdir": str(self.config.stage_workdir(stage)),
                "timeout_seconds": self.config.stage_timeout_seconds,
                "mode": mode,
            },
        )

    def run(self) -> dict[str, Any]:
        state = self.state_store.load()
        self.runtime_logger.run_started(state=state.to_dict())

        if state.pipeline_status == "complete" and state.recovery_point == "complete":
            self.runtime_logger.run_finished(state=state.to_dict())
            return self._finalize_summary(state)

        current_state = state
        start_index = self._starting_index(current_state)
        completed_stages = self._completed_stages(current_state)
        stage_count = len(self.config.pipeline_stages)

        for index, stage in enumerate(self.config.pipeline_stages[start_index:], start=start_index):
            if stage in completed_stages:
                continue

            adapter = self._stage_adapter_for(stage)
            context = self._stage_context(current_state, stage, index)
            started_at = utc_now()
            current_state = self.state_store.save_stage_started(
                current_state,
                stage=stage,
                details=context.metadata,
                recovery_point=stage,
            )
            self.runtime_logger.stage_started(stage)

            if not self.config.is_stage_enabled(stage) or context.mode == "disabled":
                step_status, verdict = self._disabled_stage_status(stage)
                finished_at = utc_now()
                current_state = self.state_store.save_stage_result(
                    current_state,
                    stage=stage,
                    step_status=step_status,
                    pipeline_status=step_status,
                    details={
                        "reason": "stage disabled",
                        "mode": context.mode,
                        **context.metadata,
                    },
                    recovery_point=stage,
                    started_at=started_at,
                    finished_at=finished_at,
                    message="Stage disabled in runtime config",
                    verdict=verdict,
                    available=False,
                )
                self.runtime_logger.stage_finished(stage, details={"reason": "stage disabled", "mode": context.mode})
                break

            try:
                result = self._execute_with_timeout(adapter, context)
            except FuturesTimeoutError as exc:
                current_state = self.state_store.record_error(
                    current_state,
                    stage=stage,
                    message=f"Stage timed out after {context.timeout_seconds}s",
                    details={"exception_type": exc.__class__.__name__, **context.metadata},
                    status="timed_out",
                    recovery_point=stage,
                )
                self.runtime_logger.error(stage, str(exc), details={"exception_type": exc.__class__.__name__})
                break
            except KeyboardInterrupt:
                current_state = self.state_store.record_error(
                    current_state,
                    stage=stage,
                    message="Stage interrupted",
                    details={"exception_type": "KeyboardInterrupt", **context.metadata},
                    status="interrupted",
                    recovery_point=stage,
                )
                self.runtime_logger.error(stage, "interrupted", details={"exception_type": "KeyboardInterrupt"})
                break
            except Exception as exc:  # pragma: no cover - defensive runtime guard
                current_state = self.state_store.record_error(
                    current_state,
                    stage=stage,
                    message=str(exc),
                    details={"exception_type": exc.__class__.__name__, **context.metadata},
                    status="failed",
                    recovery_point=stage,
                )
                self.runtime_logger.error(stage, str(exc), details={"exception_type": exc.__class__.__name__})
                break

            finished_at = utc_now()
            if hasattr(result, "to_state_step"):
                result_payload = result.to_state_step()
                step_status = str(result_payload.get("status", "complete"))
                verdict = str(result_payload.get("verdict", ""))
                message = str(result_payload.get("message", ""))
                available = bool(result_payload.get("available", True))
                details = self._stage_result_to_summary(result_payload.get("details", {}))
                recovery_point = str(result_payload.get("recovery_point", "")) or (
                    "complete" if index + 1 >= stage_count and step_status == "complete" else self.config.pipeline_stages[index + 1]
                )
            else:
                result_mapping = dict(result) if isinstance(result, Mapping) else {"details": {"result": result}}
                step_status = str(result_mapping.get("status", "complete"))
                verdict = str(result_mapping.get("verdict", ""))
                message = str(result_mapping.get("message", ""))
                available = bool(result_mapping.get("available", True))
                details = self._stage_result_to_summary(result_mapping.get("details", {}))
                recovery_point = str(result_mapping.get("recovery_point", "")) or (
                    "complete" if index + 1 >= stage_count and step_status == "complete" else self.config.pipeline_stages[index + 1]
                )

            pipeline_status = "complete" if step_status == "complete" and index + 1 >= stage_count else "running"
            if step_status == "waiting_for_battle":
                pipeline_status = "waiting_for_battle"
            elif _status_is_failure(step_status):
                pipeline_status = step_status

            current_state = self.state_store.save_stage_result(
                current_state,
                stage=stage,
                step_status=step_status,
                pipeline_status=pipeline_status,
                details={
                    **context.metadata,
                    **details,
                },
                recovery_point=recovery_point,
                started_at=started_at,
                finished_at=finished_at,
                message=message,
                verdict=verdict,
                available=available,
            )
            self.runtime_logger.stage_finished(stage, details=details)

            if step_status == "waiting_for_battle" or _status_is_failure(step_status):
                break

            if pipeline_status == "complete":
                break

        if current_state.pipeline_status == "running":
            completed_stages = self._completed_stages(current_state)
            if all(
                stage in completed_stages or not self.config.is_stage_enabled(stage)
                for stage in self.config.pipeline_stages
            ):
                current_state = self.state_store.save_stage_result(
                    current_state,
                    stage=current_state.current_stage or self.config.pipeline_stages[-1],
                    step_status="complete",
                    pipeline_status="complete",
                    details={"reason": "pipeline already complete"},
                    recovery_point="complete",
                    started_at=current_state.timestamp or utc_now(),
                    finished_at=utc_now(),
                    message="Pipeline completed",
                    verdict="",
                    available=True,
                )

        self.runtime_logger.run_finished(state=current_state.to_dict())
        return self._finalize_summary(current_state)
