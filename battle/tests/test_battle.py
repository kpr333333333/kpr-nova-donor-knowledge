from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO_ROOT / "battle" / "battle.py"
MODULE_DIR = MODULE_PATH.parent


def load_module():
    if str(MODULE_DIR) not in sys.path:
        sys.path.insert(0, str(MODULE_DIR))
    spec = importlib.util.spec_from_file_location("donor_battle", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def write_approved_card(
    path: Path,
    *,
    status: str = "accepted",
    candidate_id: str = "donor-2026-07-29-anthropic-cookbook-abc123",
    commit: str = "abc123",
    pattern: str = "agent workflow and coding practice pattern",
    description: str = "Example donor card for battle gate tests.",
    why_useful_for_nova: str = "Useful for designing coding agents, tool orchestration, and LLM-assisted workflows.",
    risks: str = "Low risk external research.",
    related_areas: str = "source:Anthropic Cookbook, repo:anthropics/anthropic-cookbook, changes:README.md (modified)",
) -> None:
    text = f"""ID: {candidate_id}
SOURCE: Anthropic Cookbook
SOURCE_URL: https://github.com/anthropics/anthropic-cookbook
COMMIT: {commit}
CATEGORY: Agent / LLM
PATTERN: {pattern}
DESCRIPTION: {description}
WHY_USEFUL_FOR_NOVA: {why_useful_for_nova}
RISKS: {risks}
RELATED_AREAS: {related_areas}
STATUS:
{status}
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_malformed_card(path: Path) -> None:
    text = """ID: broken-card
SOURCE: Anthropic Cookbook
STATUS:
accepted
"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class BattleGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_module()

    def test_approved_card_populates_queue_and_creates_report(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_approved_card(root / "review" / "approved" / "2026-07-29" / "card" / "knowledge_card.md")
            config = self.mod.load_config(root, battle_root=root / "battle", review_root=root / "review")
            summary = self.mod.sync_battle_gate(config)
            state = json.loads((root / "battle" / "state.json").read_text(encoding="utf-8"))
            records = list(state["records"].values())
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["verdict"], "PASS")
            self.assertEqual(state["queue"]["pending"], [])
            self.assertEqual(len(state["queue"]["completed"]), 1)
            self.assertTrue((root / "battle" / "queue" / "2026-07-29" / "donor-2026-07-29-anthropic-cookbook-abc123" / "battle_candidate.json").is_file())
            self.assertTrue((root / "battle" / "reports" / "2026-07-29" / "donor-2026-07-29-anthropic-cookbook-abc123" / "battle_report.md").is_file())
            self.assertTrue((root / "battle" / "reports" / "2026-07-29" / "donor-2026-07-29-anthropic-cookbook-abc123" / "battle_report.json").is_file())
            manifest = (root / "battle" / "manifest.yaml").read_text(encoding="utf-8")
            self.assertIn("knowledge_id: \"donor-2026-07-29-anthropic-cookbook-abc123\"", manifest)
            self.assertIn("verdict: \"PASS\"", manifest)
            self.assertEqual(summary["results"][-1]["status"], "evaluated")

    def test_pass_warn_reject_verdicts_are_saved(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_approved_card(
                root / "review" / "approved" / "2026-07-29" / "pass" / "knowledge_card.md",
                candidate_id="card-pass",
                pattern="architecture and workflow pattern",
                risks="Low risk external research.",
            )
            write_approved_card(
                root / "review" / "approved" / "2026-07-29" / "warn" / "knowledge_card.md",
                candidate_id="card-warn",
                description="Useful but medium confidence pattern.",
                risks="Medium risk follow-up review requested.",
            )
            write_approved_card(
                root / "review" / "approved" / "2026-07-29" / "reject" / "knowledge_card.md",
                candidate_id="card-reject",
                pattern="duplicate pattern",
                description="This is a duplicate candidate.",
                risks="Low risk external research.",
            )
            config = self.mod.load_config(root, battle_root=root / "battle", review_root=root / "review")
            self.mod.sync_battle_gate(config)
            state = json.loads((root / "battle" / "state.json").read_text(encoding="utf-8"))
            verdicts = {record["knowledge_id"]: record["verdict"] for record in state["records"].values()}
            self.assertEqual(verdicts["card-pass"], "PASS")
            self.assertEqual(verdicts["card-warn"], "WARN")
            self.assertEqual(verdicts["card-reject"], "REJECT")
            manifest = (root / "battle" / "manifest.yaml").read_text(encoding="utf-8")
            self.assertIn("verdict: \"PASS\"", manifest)
            self.assertIn("verdict: \"WARN\"", manifest)
            self.assertIn("verdict: \"REJECT\"", manifest)

    def test_repeat_run_does_not_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_approved_card(root / "review" / "approved" / "2026-07-29" / "card" / "knowledge_card.md")
            config = self.mod.load_config(root, battle_root=root / "battle", review_root=root / "review")
            first = self.mod.sync_battle_gate(config)
            second = self.mod.sync_battle_gate(config)
            state = json.loads((root / "battle" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state["records"]), 1)
            self.assertEqual(len(state["queue"]["completed"]), 1)
            self.assertEqual(len(list((root / "battle" / "reports").rglob("battle_report.md"))), 1)
            self.assertTrue(any(result["status"] in {"skipped", "restored"} for result in second["results"]))
            self.assertGreaterEqual(len(first["results"]), 1)

    def test_state_restores_after_restart(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            approved = root / "review" / "approved" / "2026-07-29" / "card" / "knowledge_card.md"
            write_approved_card(approved)
            config = self.mod.load_config(root, battle_root=root / "battle", review_root=root / "review")
            state = self.mod.load_state(root / "battle" / "state.json")
            self.mod.create_queue_record(config=config, card_path=approved, state=state)
            reloaded = load_module()
            reloaded_config = reloaded.load_config(root, battle_root=root / "battle", review_root=root / "review")
            summary = reloaded.sync_battle_gate(reloaded_config)
            restored_state = json.loads((root / "battle" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(restored_state["queue"]["pending"], [])
            self.assertEqual(len(restored_state["queue"]["completed"]), 1)
            self.assertEqual(len(restored_state["records"]), 1)
            self.assertTrue(any(result["status"] in {"restored", "evaluated"} for result in summary["results"]))

    def test_single_item_error_does_not_break_queue(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_approved_card(root / "review" / "approved" / "2026-07-29" / "good" / "knowledge_card.md", candidate_id="card-good")
            write_malformed_card(root / "review" / "approved" / "2026-07-29" / "bad" / "knowledge_card.md")
            config = self.mod.load_config(root, battle_root=root / "battle", review_root=root / "review")
            summary = self.mod.sync_battle_gate(config)
            state = json.loads((root / "battle" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state["records"]), 1)
            self.assertIn("card-good", {record["knowledge_id"] for record in state["records"].values()})
            self.assertGreaterEqual(len(state["errors"]), 1)
            self.assertTrue(any(result["status"] == "error" for result in summary["results"]))

    def test_manifest_updates_after_evaluation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            write_approved_card(root / "review" / "approved" / "2026-07-29" / "card" / "knowledge_card.md", candidate_id="card-manifest")
            config = self.mod.load_config(root, battle_root=root / "battle", review_root=root / "review")
            self.mod.sync_battle_gate(config)
            manifest = self.mod.load_manifest(root / "battle" / "manifest.yaml")
            self.assertEqual(len(manifest["evaluations"]), 1)
            item = manifest["evaluations"][0]
            self.assertEqual(item["knowledge_id"], "card-manifest")
            self.assertEqual(item["status"], "evaluated")
            self.assertEqual(item["verdict"], "PASS")

    def test_adapter_error_does_not_break_battle_chain(self) -> None:
        class BrokenAdapter:
            name = "broken"
            provider = "broken"
            model_name = "broken-model"

            def evaluate(self, request):
                raise RuntimeError("adapter unavailable")

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            approved = root / "review" / "approved" / "2026-07-29" / "card" / "knowledge_card.md"
            write_approved_card(approved, candidate_id="card-chain")
            config = self.mod.load_config(root, battle_root=root / "battle", review_root=root / "review")
            runtime = self.mod.load_runtime_config(config.config_path)
            card = self.mod.parse_approved_card(approved)
            request = self.mod.build_evaluation_request(
                config=config,
                runtime=runtime,
                card=card,
                created_date="2026-07-29",
                source_path=approved,
            )
            result, errors, selected = self.mod.evaluate_card_with_chain(
                card=card,
                request=request,
                adapters=[BrokenAdapter(), self.mod.build_adapter("mock", settings=runtime)],
                runtime=runtime,
            )
            self.assertEqual(selected, "mock")
            self.assertGreaterEqual(len(errors), 1)
            self.assertEqual(result.model, "mock")
            self.assertIn(result.verdict, {"PASS", "WARN", "REJECT"})

    def test_config_file_reads_enabled_adapters(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            config_path = root / "config.yaml"
            config_path.write_text(
                """enabled_adapters:
  - kimi
  - deepseek
model_names:
  kimi: kimi-k2
  deepseek: deepseek-chat
timeout_seconds: 45
fallback_policy:
  mode: mock
  on_error: continue
""",
                encoding="utf-8",
            )
            runtime = self.mod.load_runtime_config(config_path)
            self.assertEqual(runtime.enabled_adapters, ["kimi", "deepseek"])
            self.assertEqual(runtime.model_names["deepseek"], "deepseek-chat")
            self.assertEqual(runtime.timeout_seconds, 45)
            self.assertEqual(runtime.fallback_policy["mode"], "mock")


if __name__ == "__main__":
    unittest.main()
