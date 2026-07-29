from __future__ import annotations

from dataclasses import dataclass

from .base import EvaluationRequest, EvaluationResult, score_candidate, utc_now


@dataclass(frozen=True)
class DeepSeekBattleAdapter:
    model_name: str = "deepseek-chat"
    name: str = "deepseek"
    provider: str = "deepseek"

    def evaluate(self, request: EvaluationRequest) -> EvaluationResult:
        scored = score_candidate(request.knowledge_card, profile="deepseek")
        return EvaluationResult(
            model=self.model_name,
            verdict=scored["verdict"],
            reason=scored["reason"],
            confidence=scored["confidence"],
            timestamp=utc_now(),
            checks=scored["checks"],
            adapter=self.name,
            provider=self.provider,
            fallback_used=True,
            fallback_reason="offline fallback to shared scoring",
        )
