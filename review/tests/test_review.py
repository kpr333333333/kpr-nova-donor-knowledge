from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO_ROOT / "review" / "review.py"


def load_module():
    spec = importlib.util.spec_from_file_location("donor_review", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def write_candidate_card(path: Path, *, status: str = "candidate", commit: str = "abc123", candidate_id: str = "donor-2026-07-29-anthropic-cookbook-abc123") -> None:
    text = f"""ID: {candidate_id}
SOURCE: Anthropic Cookbook
SOURCE_URL: https://github.com/anthropics/anthropic-cookbook
COMMIT: {commit}
CATEGORY: Agent / LLM
PATTERN: agent workflow and coding practice pattern
DESCRIPTION: Example donor card for review gate tests.
WHY_USEFUL_FOR_NOVA: Useful for designing coding agents, tool orchestration, and LLM-assisted workflows.
RISKS: Treat as external research until explicitly approved for Nova usage.
RELATED_AREAS: source:Anthropic Cookbook, repo:anthropics/anthropic-cookbook, changes:README.md (modified)
STATUS:
{status}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ReviewGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_module()

    def test_candidate_populates_pending(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "candidates").mkdir()
            (root / "review" / "pending").mkdir(parents=True)
            (root / "review" / "approved").mkdir(parents=True)
            (root / "review" / "rejected").mkdir(parents=True)
            write_candidate_card(root / "candidates" / "2026-07-29" / "card" / "knowledge_card.md")
            config = self.mod.load_config(root, review_root=root / "review", candidates_root=root / "candidates")
            summary = self.mod.sync_review_gate(config)
            pending_cards = list((root / "review" / "pending").rglob("knowledge_card.md"))
            self.assertEqual(len(pending_cards), 1)
            self.assertEqual(summary["results"][0]["status"], "queued")
            state = json.loads((root / "review" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state["records"]), 1)
            self.assertIn("pending", state["queue"])

    def test_approve_moves_to_approved(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "candidates").mkdir()
            write_candidate_card(root / "candidates" / "2026-07-29" / "card" / "knowledge_card.md")
            config = self.mod.load_config(root, review_root=root / "review", candidates_root=root / "candidates")
            self.mod.sync_review_gate(config)
            state = self.mod.load_state(root / "review" / "state.json")
            fingerprint, record = next(iter(state["records"].items()))
            result = self.mod.approve_candidate(config=config, candidate_id=record["id"], reviewer="alice", state=state)
            approved_cards = list((root / "review" / "approved").rglob("knowledge_card.md"))
            self.assertEqual(result["status"], "accepted")
            self.assertEqual(len(approved_cards), 1)
            approved_text = approved_cards[0].read_text(encoding="utf-8")
            self.assertIn("STATUS:\naccepted", approved_text)
            updated = json.loads((root / "review" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(updated["records"][fingerprint]["status"], "accepted")

    def test_reject_moves_to_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "candidates").mkdir()
            write_candidate_card(root / "candidates" / "2026-07-29" / "card" / "knowledge_card.md")
            config = self.mod.load_config(root, review_root=root / "review", candidates_root=root / "candidates")
            self.mod.sync_review_gate(config)
            state = self.mod.load_state(root / "review" / "state.json")
            fingerprint, record = next(iter(state["records"].items()))
            result = self.mod.reject_candidate(config=config, candidate_id=record["id"], reviewer="bob", state=state)
            rejected_cards = list((root / "review" / "rejected").rglob("knowledge_card.md"))
            self.assertEqual(result["status"], "declined")
            self.assertEqual(len(rejected_cards), 1)
            rejected_text = rejected_cards[0].read_text(encoding="utf-8")
            self.assertIn("STATUS:\ndeclined", rejected_text)
            updated = json.loads((root / "review" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(updated["records"][fingerprint]["status"], "declined")

    def test_repeat_run_does_not_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "candidates").mkdir()
            write_candidate_card(root / "candidates" / "2026-07-29" / "card" / "knowledge_card.md")
            config = self.mod.load_config(root, review_root=root / "review", candidates_root=root / "candidates")
            first = self.mod.sync_review_gate(config)
            second = self.mod.sync_review_gate(config)
            pending_cards = list((root / "review" / "pending").rglob("knowledge_card.md"))
            self.assertEqual(len(pending_cards), 1)
            self.assertEqual(first["results"][0]["status"], "queued")
            self.assertEqual(second["results"][0]["status"], "restored")

    def test_state_restores_after_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "candidates").mkdir()
            write_candidate_card(root / "candidates" / "2026-07-29" / "card" / "knowledge_card.md")
            config = self.mod.load_config(root, review_root=root / "review", candidates_root=root / "candidates")
            self.mod.sync_review_gate(config)
            reloaded = load_module()
            config2 = reloaded.load_config(root, review_root=root / "review", candidates_root=root / "candidates")
            summary = reloaded.sync_review_gate(config2)
            self.assertTrue((root / "review" / "state.json").is_file())
            self.assertGreaterEqual(len(summary["results"]), 1)
            pending_cards = list((root / "review" / "pending").rglob("knowledge_card.md"))
            self.assertEqual(len(pending_cards), 1)

    def test_manifest_updates(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "candidates").mkdir()
            write_candidate_card(root / "candidates" / "2026-07-29" / "card" / "knowledge_card.md")
            config = self.mod.load_config(root, review_root=root / "review", candidates_root=root / "candidates")
            self.mod.sync_review_gate(config)
            manifest = (root / "review" / "manifest.yaml").read_text(encoding="utf-8")
            self.assertIn("knowledge:", manifest)
            self.assertIn("status: \"pending\"", manifest)
            state = self.mod.load_state(root / "review" / "state.json")
            _, record = next(iter(state["records"].items()))
            self.mod.approve_candidate(config=config, candidate_id=record["id"], reviewer="alice", state=state)
            manifest_after = (root / "review" / "manifest.yaml").read_text(encoding="utf-8")
            self.assertIn("status: \"accepted\"", manifest_after)
            self.assertIn("reviewer: \"alice\"", manifest_after)


if __name__ == "__main__":
    unittest.main()
