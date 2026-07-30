from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..state import utc_now
from .base import StageAdapter, StageExecutionContext, StageHealth, StageResult


def _summarize_results(summary: dict[str, Any]) -> dict[str, Any]:
    results = summary.get("results", [])
    return {
        "result_count": len(results) if isinstance(results, list) else 0,
        "updated_at": summary.get("updated_at", ""),
        "reports_root": summary.get("reports_root", ""),
        "runtime": summary.get("runtime", {}),
    }


def _load_battle_module(repo_root: Path):
    battle_dir = repo_root / "battle"
    if str(battle_dir) not in sys.path:
        sys.path.insert(0, str(battle_dir))
    from battle import battle as battle_module  # type: ignore[import-not-found]

    return battle_module


@dataclass
class BattleStageAdapter(StageAdapter):
    stage_name: str = "battle"
    battle_fn: Callable[..., dict[str, Any]] | None = None
    module_loader: Callable[[Path], Any] = _load_battle_module

    def health_check(self, context: StageExecutionContext | None = None) -> StageHealth:
        mode = getattr(context, "mode", "mock")
        return StageHealth(
            stage_name=self.stage_name,
            ok=mode == "real",
            checked_at=utc_now(),
            details={
                "mode": mode,
                "status": "available" if mode == "real" else "unavailable",
            },
        )

    def execute(self, context: StageExecutionContext) -> StageResult:
        if context.mode != "real":
            return StageResult(
                stage_name=self.stage_name,
                status="waiting_for_battle",
                started_at=utc_now(),
                finished_at=utc_now(),
                recovery_point="battle",
                details={
                    "reason": "battle stage disabled or mock mode",
                    "mode": context.mode,
                },
                message="Battle stage unavailable",
                verdict="WARN — BATTLE_NOT_AVAILABLE",
                available=False,
            )

        battle_module = self.module_loader(context.repo_root)
        battle_config = battle_module.load_config(context.repo_root)
        battle_callable = self.battle_fn or battle_module.sync_battle_gate
        summary = battle_callable(battle_config)
        return StageResult(
            stage_name=self.stage_name,
            status="complete",
            started_at=utc_now(),
            finished_at=utc_now(),
            recovery_point="complete",
            details=_summarize_results(summary),
        )
