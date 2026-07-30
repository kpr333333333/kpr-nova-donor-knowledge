from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from review.review import load_config, sync_review_gate

from ..state import utc_now
from .base import StageAdapter, StageExecutionContext, StageHealth, StageResult


def _summarize_results(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "result_count": len(summary.get("results", [])) if isinstance(summary.get("results", []), list) else 0,
        "updated_at": summary.get("updated_at", ""),
        "manifest_path": summary.get("manifest_path", ""),
    }


@dataclass
class ReviewStageAdapter(StageAdapter):
    stage_name: str = "review"
    review_fn: Callable[..., dict[str, Any]] = sync_review_gate
    config_loader: Callable[..., Any] = load_config

    def health_check(self, context: StageExecutionContext | None = None) -> StageHealth:
        return StageHealth(
            stage_name=self.stage_name,
            ok=True,
            checked_at=utc_now(),
            details={
                "mode": getattr(context, "mode", "real"),
                "review_fn": getattr(self.review_fn, "__name__", "sync_review_gate"),
            },
        )

    def execute(self, context: StageExecutionContext) -> StageResult:
        config = self.config_loader(context.repo_root)
        summary = self.review_fn(config)
        return StageResult(
            stage_name=self.stage_name,
            status="complete",
            started_at=utc_now(),
            finished_at=utc_now(),
            recovery_point="battle",
            details=_summarize_results(summary),
        )
