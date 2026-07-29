from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _contains(text: str, needles: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(needle in lowered for needle in needles)


@dataclass(frozen=True)
class MockBattleAdapter:
    name: str = "mock"

    def evaluate(self, card: Any) -> dict[str, Any]:
        usefulness = "PASS" if _contains(
            " ".join([card.pattern, card.description, card.why_useful_for_nova]),
            ("pattern", "workflow", "architecture", "practice", "analysis", "security", "knowledge"),
        ) else "WARN"
        correctness = "PASS" if card.source_url.startswith("https://github.com/") and card.commit else "REJECT"
        duplication = "REJECT" if _contains(
            " ".join([card.pattern, card.description, card.related_areas]),
            ("duplicate", "repeat", "redundant"),
        ) else "PASS"
        risk = "REJECT" if _contains(card.risks, ("critical", "block")) else ("WARN" if _contains(card.risks, ("high", "medium")) else "PASS")
        verdict = "PASS"
        if "REJECT" in {correctness, duplication, risk}:
            verdict = "REJECT"
        elif "WARN" in {usefulness, correctness, duplication, risk}:
            verdict = "WARN"
        notes = []
        if usefulness != "PASS":
            notes.append("Usefulness needs additional review.")
        if correctness != "PASS":
            notes.append("Source validation failed.")
        if duplication != "PASS":
            notes.append("Possible overlap or duplicate pattern detected.")
        if risk != "PASS":
            notes.append("Risk profile requires caution.")
        if not notes:
            notes.append("Approved candidate is suitable for donor knowledge review.")
        return {
            "checks": {
                "usefulness": usefulness,
                "correctness": correctness,
                "duplication": duplication,
                "risk": risk,
            },
            "verdict": verdict,
            "review_notes": " ".join(notes),
        }
