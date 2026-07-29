from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO_ROOT / "extractor" / "extractor.py"


def load_module():
    spec = importlib.util.spec_from_file_location("donor_extractor", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def write_incoming_artifact(path: Path, *, commit: str = "abc123", collected_at: str = "2026-07-29T14:00:00Z", source_name: str = "Anthropic Cookbook", source_url: str = "https://github.com/anthropics/anthropic-cookbook", category: str = "Agent / LLM", repo: str = "anthropics/anthropic-cookbook", changes: list[dict[str, object]] | None = None) -> None:
    payload = {
        "source": {
            "name": source_name,
            "url": source_url,
            "category": category,
            "priority": 1,
            "repo": repo,
        },
        "commit": commit,
        "commit_date": "2026-07-29T13:59:00Z",
        "collected_at": collected_at,
        "previous_commit": None,
        "changes": changes if changes is not None else [{"filename": "README.md", "status": "modified", "additions": 3, "deletions": 1, "changes": 4}],
        "note": "latest commit snapshot",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class ExtractorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_module()

    def test_loads_config_and_template_paths(self) -> None:
        config = self.mod.load_config(REPO_ROOT / "extractor" / "config.yaml", repo_root=REPO_ROOT)
        self.assertTrue(config.incoming_root.name == "incoming")
        self.assertTrue(config.candidates_root.name == "candidates")
        self.assertEqual(config.candidate_filename, "knowledge_card.md")

    def test_valid_incoming_file_creates_knowledge_card(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "extractor").mkdir(parents=True)
            (root / "extractor" / "templates").mkdir(parents=True)
            (root / "incoming").mkdir()
            (root / "candidates").mkdir()
            (root / "extractor" / "config.yaml").write_text(
                "incoming_root: incoming\ncandidates_root: candidates\nstate_file: extractor/state.json\ntemplate_path: extractor/templates/knowledge_card.md\ncandidate_filename: knowledge_card.md\ndefault_status: candidate\n",
                encoding="utf-8",
            )
            (root / "extractor" / "templates" / "knowledge_card.md").write_text(
                "ID: ${id}\nSOURCE: ${source_name}\nSOURCE_URL: ${source_url}\nCOMMIT: ${commit}\nCATEGORY: ${category}\nPATTERN: ${pattern}\nDESCRIPTION: ${description}\nWHY_USEFUL_FOR_NOVA: ${why_useful_for_nova}\nRISKS: ${risks}\nRELATED_AREAS: ${related_areas}\nSTATUS:\n${status}\n",
                encoding="utf-8",
            )
            write_incoming_artifact(root / "incoming" / "anthropic-cookbook_abc123.json")
            config = self.mod.load_config(root / "extractor" / "config.yaml", repo_root=root)
            summary = self.mod.run_extractor(config)
            cards = list((root / "candidates").rglob("knowledge_card.md"))
            self.assertEqual(summary["processed_count"], 1)
            self.assertEqual(len(cards), 1)
            card_text = cards[0].read_text(encoding="utf-8")
            self.assertIn("Anthropic Cookbook", card_text)
            self.assertIn("STATUS:", card_text)
            state = json.loads((root / "extractor" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state["processed"]), 1)

    def test_repeat_processing_does_not_create_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "extractor" / "templates").mkdir(parents=True)
            (root / "incoming").mkdir(parents=True)
            (root / "candidates").mkdir(parents=True)
            (root / "extractor" / "config.yaml").write_text(
                "incoming_root: incoming\ncandidates_root: candidates\nstate_file: extractor/state.json\ntemplate_path: extractor/templates/knowledge_card.md\ncandidate_filename: knowledge_card.md\ndefault_status: candidate\n",
                encoding="utf-8",
            )
            (root / "extractor" / "templates" / "knowledge_card.md").write_text(
                "ID: ${id}\nSOURCE: ${source_name}\nSOURCE_URL: ${source_url}\nCOMMIT: ${commit}\nCATEGORY: ${category}\nPATTERN: ${pattern}\nDESCRIPTION: ${description}\nWHY_USEFUL_FOR_NOVA: ${why_useful_for_nova}\nRISKS: ${risks}\nRELATED_AREAS: ${related_areas}\nSTATUS:\n${status}\n",
                encoding="utf-8",
            )
            write_incoming_artifact(root / "incoming" / "anthropic-cookbook_abc123.json")
            config = self.mod.load_config(root / "extractor" / "config.yaml", repo_root=root)
            first = self.mod.run_extractor(config)
            second = self.mod.run_extractor(config)
            cards = list((root / "candidates").rglob("knowledge_card.md"))
            self.assertEqual(first["processed_count"], 1)
            self.assertEqual(second["skipped_count"], 1)
            self.assertEqual(len(cards), 1)

    def test_error_incoming_file_is_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "extractor" / "templates").mkdir(parents=True)
            (root / "incoming").mkdir(parents=True)
            (root / "candidates").mkdir(parents=True)
            (root / "extractor" / "config.yaml").write_text(
                "incoming_root: incoming\ncandidates_root: candidates\nstate_file: extractor/state.json\ntemplate_path: extractor/templates/knowledge_card.md\ncandidate_filename: knowledge_card.md\ndefault_status: candidate\n",
                encoding="utf-8",
            )
            (root / "extractor" / "templates" / "knowledge_card.md").write_text(
                "ID: ${id}\nSOURCE: ${source_name}\nSOURCE_URL: ${source_url}\nCOMMIT: ${commit}\nCATEGORY: ${category}\nPATTERN: ${pattern}\nDESCRIPTION: ${description}\nWHY_USEFUL_FOR_NOVA: ${why_useful_for_nova}\nRISKS: ${risks}\nRELATED_AREAS: ${related_areas}\nSTATUS:\n${status}\n",
                encoding="utf-8",
            )
            (root / "incoming" / "broken.json").write_text("{not-json", encoding="utf-8")
            config = self.mod.load_config(root / "extractor" / "config.yaml", repo_root=root)
            summary = self.mod.run_extractor(config)
            self.assertEqual(summary["error_count"], 1)
            state = json.loads((root / "extractor" / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(len(state["errors"]), 1)

    def test_state_is_saved(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "extractor" / "templates").mkdir(parents=True)
            (root / "incoming").mkdir(parents=True)
            (root / "candidates").mkdir(parents=True)
            (root / "extractor" / "config.yaml").write_text(
                "incoming_root: incoming\ncandidates_root: candidates\nstate_file: extractor/state.json\ntemplate_path: extractor/templates/knowledge_card.md\ncandidate_filename: knowledge_card.md\ndefault_status: candidate\n",
                encoding="utf-8",
            )
            (root / "extractor" / "templates" / "knowledge_card.md").write_text(
                "ID: ${id}\nSOURCE: ${source_name}\nSOURCE_URL: ${source_url}\nCOMMIT: ${commit}\nCATEGORY: ${category}\nPATTERN: ${pattern}\nDESCRIPTION: ${description}\nWHY_USEFUL_FOR_NOVA: ${why_useful_for_nova}\nRISKS: ${risks}\nRELATED_AREAS: ${related_areas}\nSTATUS:\n${status}\n",
                encoding="utf-8",
            )
            write_incoming_artifact(root / "incoming" / "anthropic-cookbook_abc123.json")
            config = self.mod.load_config(root / "extractor" / "config.yaml", repo_root=root)
            self.mod.run_extractor(config)
            state_path = root / "extractor" / "state.json"
            self.assertTrue(state_path.is_file())
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["schema_version"], 1)
            self.assertIsNotNone(state["updated_at"])

    def test_recovery_after_restart_processes_in_progress_item(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "extractor" / "templates").mkdir(parents=True)
            (root / "incoming").mkdir(parents=True)
            (root / "candidates").mkdir(parents=True)
            (root / "extractor" / "config.yaml").write_text(
                "incoming_root: incoming\ncandidates_root: candidates\nstate_file: extractor/state.json\ntemplate_path: extractor/templates/knowledge_card.md\ncandidate_filename: knowledge_card.md\ndefault_status: candidate\n",
                encoding="utf-8",
            )
            (root / "extractor" / "templates" / "knowledge_card.md").write_text(
                "ID: ${id}\nSOURCE: ${source_name}\nSOURCE_URL: ${source_url}\nCOMMIT: ${commit}\nCATEGORY: ${category}\nPATTERN: ${pattern}\nDESCRIPTION: ${description}\nWHY_USEFUL_FOR_NOVA: ${why_useful_for_nova}\nRISKS: ${risks}\nRELATED_AREAS: ${related_areas}\nSTATUS:\n${status}\n",
                encoding="utf-8",
            )
            incoming_path = root / "incoming" / "anthropic-cookbook_abc123.json"
            write_incoming_artifact(incoming_path, commit="abc123")
            fingerprint = self.mod.sha256_file(incoming_path)
            state = {
                "schema_version": 1,
                "updated_at": "2026-07-29T14:00:00Z",
                "processed": {},
                "in_progress": {
                    fingerprint: {
                        "artifact": str(incoming_path),
                        "source_name": "Anthropic Cookbook",
                        "commit": "abc123",
                        "collected_date": "2026-07-29",
                        "output_path": str(root / "candidates" / "2026-07-29" / "anthropic-cookbook-abc123" / "knowledge_card.md"),
                        "started_at": "2026-07-29T14:00:01Z",
                    }
                },
                "errors": {},
            }
            (root / "extractor" / "state.json").write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
            config = self.mod.load_config(root / "extractor" / "config.yaml", repo_root=root)
            summary = self.mod.run_extractor(config)
            self.assertEqual(summary["processed_count"], 1)
            cards = list((root / "candidates").rglob("knowledge_card.md"))
            self.assertEqual(len(cards), 1)
            state_after = json.loads((root / "extractor" / "state.json").read_text(encoding="utf-8"))
            self.assertIn(fingerprint, state_after["processed"])
            self.assertNotIn(fingerprint, state_after["in_progress"])


if __name__ == "__main__":
    unittest.main()
