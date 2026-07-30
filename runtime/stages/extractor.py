from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from extractor.extractor import load_config, run_extractor

from ..state import utc_now
from .base import StageAdapter, StageExecutionContext, StageHealth, StageResult


def _summarize_results(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "processed_count": summary.get("processed_count", 0),
        "skipped_count": summary.get("skipped_count", 0),
        "error_count": summary.get("error_count", 0),
        "updated_at": summary.get("updated_at", ""),
        "candidates_root": summary.get("candidates_root", ""),
    }


@dataclass
class ExtractorStageAdapter(StageAdapter):
    stage_name: str = "extractor"
    extractor_fn: Callable[..., dict[str, Any]] = run_extractor
    config_loader: Callable[[Path, Path | None], Any] = load_config

    def health_check(self, context: StageExecutionContext | None = None) -> StageHealth:
        return StageHealth(
            stage_name=self.stage_name,
            ok=True,
            checked_at=utc_now(),
            details={
                "mode": getattr(context, "mode", "real"),
                "extractor_fn": getattr(self.extractor_fn, "__name__", "run_extractor"),
            },
        )

    def execute(self, context: StageExecutionContext) -> StageResult:
        config_path = context.repo_root / "extractor" / "config.yaml"
        config = self.config_loader(config_path, repo_root=context.repo_root)
        summary = self.extractor_fn(config)
        return StageResult(
            stage_name=self.stage_name,
            status="complete",
            started_at=utc_now(),
            finished_at=utc_now(),
            recovery_point="review",
            details=_summarize_results(summary),
        )
