from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from collector.collector import collect

from ..state import utc_now
from .base import StageAdapter, StageExecutionContext, StageHealth, StageResult


def _summarize_results(summary: dict[str, Any]) -> dict[str, Any]:
    results = summary.get("results", [])
    collected = [item for item in results if isinstance(item, dict) and item.get("status") == "collected"]
    errors = [item for item in results if isinstance(item, dict) and item.get("status") == "error"]
    return {
        "result_count": len(results) if isinstance(results, list) else 0,
        "collected_count": len(collected),
        "error_count": len(errors),
        "updated_at": summary.get("updated_at", ""),
        "incoming_root": summary.get("incoming_root", ""),
    }


@dataclass
class CollectorStageAdapter(StageAdapter):
    stage_name: str = "collector"
    collector_fn: Callable[..., dict[str, Any]] = collect

    def health_check(self, context: StageExecutionContext | None = None) -> StageHealth:
        return StageHealth(
            stage_name=self.stage_name,
            ok=True,
            checked_at=utc_now(),
            details={
                "mode": getattr(context, "mode", "real"),
                "collector_fn": getattr(self.collector_fn, "__name__", "collect"),
            },
        )

    def execute(self, context: StageExecutionContext) -> StageResult:
        sources_path = context.repo_root / "sources" / "sources.yaml"
        summary = self.collector_fn(
            repo_root=context.repo_root,
            sources_path=sources_path,
            state_path=context.repo_root / "collector" / "state.json",
            incoming_root=context.repo_root / "incoming",
        )
        return StageResult(
            stage_name=self.stage_name,
            status="complete",
            started_at=utc_now(),
            finished_at=utc_now(),
            recovery_point="extractor",
            details=_summarize_results(summary),
        )
