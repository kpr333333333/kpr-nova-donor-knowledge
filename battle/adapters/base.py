from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol


UTC = timezone.utc


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class EvaluationCriteria:
    usefulness: str = "required"
    correctness: str = "required"
    duplication: str = "required"
    risk: str = "required"
    relevance_to_nova: str = "required"


@dataclass(frozen=True)
class EvaluationRequest:
    knowledge_card: Any
    source_metadata: dict[str, Any]
    criteria: EvaluationCriteria
    fallback_mode: str = "mock"
    timeout_seconds: int = 30


@dataclass(frozen=True)
class EvaluationResult:
    model: str
    verdict: str
    reason: str
    confidence: float
    timestamp: str
    checks: dict[str, str] = field(default_factory=dict)
    adapter: str = ""
    provider: str = ""
    fallback_used: bool = False
    fallback_reason: str = ""


class BattleAdapter(Protocol):
    name: str
    provider: str
    model_name: str

    def evaluate(self, request: EvaluationRequest) -> EvaluationResult:
        """Evaluate a donor knowledge candidate."""


def contains_any(text: str, needles: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(needle in lowered for needle in needles)


def score_candidate(card: Any, *, profile: str = "generic") -> dict[str, Any]:
    text = " ".join(
        [
            str(getattr(card, "pattern", "")),
            str(getattr(card, "description", "")),
            str(getattr(card, "why_useful_for_nova", "")),
            str(getattr(card, "related_areas", "")),
        ]
    ).lower()
    risks = str(getattr(card, "risks", "")).lower()
    source_url = str(getattr(card, "source_url", ""))

    usefulness = "PASS" if contains_any(text, ("pattern", "workflow", "architecture", "practice", "analysis", "security", "knowledge", "agent")) else "WARN"
    correctness = "PASS" if source_url.startswith("https://github.com/") and str(getattr(card, "commit", "")) else "REJECT"
    duplication = "REJECT" if contains_any(text, ("duplicate", "repeat", "redundant")) else "PASS"
    risk = "REJECT" if contains_any(risks, ("critical", "block")) else ("WARN" if contains_any(risks, ("high", "medium")) else "PASS")
    relevance = "PASS" if contains_any(text, ("nova", "agent", "coding", "security", "architecture", "workflow")) else "WARN"

    if profile == "kimi":
        usefulness = "PASS" if contains_any(text, ("documentation", "long context", "analysis", "workflow", "knowledge")) else usefulness
        relevance = "PASS" if contains_any(text, ("documentation", "analysis", "knowledge", "architecture")) else relevance
    elif profile == "deepseek":
        correctness = "PASS" if source_url.startswith("https://github.com/") and str(getattr(card, "commit", "")) else "REJECT"
        duplication = "REJECT" if contains_any(text, ("duplicate", "repeat", "redundant", "similar")) else duplication
    elif profile == "qwen":
        relevance = "PASS" if contains_any(text, ("architecture", "requirements", "design", "interface")) else relevance
        usefulness = "PASS" if contains_any(text, ("architecture", "requirements", "design", "pattern")) else usefulness

    verdict = "PASS"
    if "REJECT" in {correctness, duplication, risk}:
        verdict = "REJECT"
    elif "WARN" in {usefulness, correctness, duplication, risk, relevance}:
        verdict = "WARN"

    reasons: list[str] = []
    if usefulness != "PASS":
        reasons.append("Usefulness needs additional review.")
    if correctness != "PASS":
        reasons.append("Source validation failed.")
    if duplication != "PASS":
        reasons.append("Possible overlap or duplicate pattern detected.")
    if risk != "PASS":
        reasons.append("Risk profile requires caution.")
    if relevance != "PASS":
        reasons.append("Relevance to Nova needs review.")
    if not reasons:
        reasons.append("Approved candidate is suitable for donor knowledge review.")

    confidence = 0.94 if verdict == "PASS" else (0.72 if verdict == "WARN" else 0.41)
    return {
        "checks": {
            "usefulness": usefulness,
            "correctness": correctness,
            "duplication": duplication,
            "risk": risk,
            "relevance_to_nova": relevance,
        },
        "verdict": verdict,
        "reason": " ".join(reasons),
        "confidence": confidence,
    }
