from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import RuntimeConfig
from .base import StageAdapter, StageExecutionContext, StageHealth, StageResult
from .battle import BattleStageAdapter
from .collector import CollectorStageAdapter
from .extractor import ExtractorStageAdapter
from .review import ReviewStageAdapter


def build_default_stage_adapters(repo_root: Path, config: RuntimeConfig) -> dict[str, StageAdapter]:
    return {
        "collector": CollectorStageAdapter(),
        "extractor": ExtractorStageAdapter(),
        "review": ReviewStageAdapter(),
        "battle": BattleStageAdapter(),
    }


__all__ = [
    "BattleStageAdapter",
    "CollectorStageAdapter",
    "ExtractorStageAdapter",
    "ReviewStageAdapter",
    "StageAdapter",
    "StageExecutionContext",
    "StageHealth",
    "StageResult",
    "build_default_stage_adapters",
]
