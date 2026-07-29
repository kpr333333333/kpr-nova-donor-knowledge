from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = REPO_ROOT / "collector" / "collector.py"


def load_module():
    spec = importlib.util.spec_from_file_location("donor_collector", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class FakeGitHubClient:
    def __init__(self, responses: dict[tuple[str, ...], dict[str, object] | Exception]):
        self.responses = responses
        self.calls: list[tuple[str, ...]] = []

    def _get(self, *key: str) -> dict[str, object]:
        self.calls.append(key)
        result = self.responses.get(key)
        if result is None:
            raise RuntimeError(f"missing response for {key}")
        if isinstance(result, Exception):
            raise result
        return result

    def repo_info(self, owner: str, repo: str) -> dict[str, object]:
        return self._get("repo_info", owner, repo)

    def latest_commit(self, owner: str, repo: str, branch: str) -> dict[str, object]:
        return self._get("latest_commit", owner, repo, branch)

    def commit(self, owner: str, repo: str, sha: str) -> dict[str, object]:
        return self._get("commit", owner, repo, sha)

    def compare(self, owner: str, repo: str, base: str, head: str) -> dict[str, object]:
        return self._get("compare", owner, repo, base, head)


class CollectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mod = load_module()

    def test_reads_sources_yaml(self) -> None:
        sources = self.mod.load_sources_catalog(REPO_ROOT / "sources" / "sources.yaml")
        self.assertEqual(len(sources), 7)
        self.assertEqual(sources[0].name, "Anthropic Cookbook")
        self.assertEqual(sources[-1].repo, "cosmicpython/book")

    def test_creates_state_and_incoming_on_first_run(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            (temp_root / "sources").mkdir()
            (temp_root / "collector").mkdir()
            (temp_root / "sources" / "sources.yaml").write_text(
                (REPO_ROOT / "sources" / "sources.yaml").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            state_path = temp_root / "collector" / "state.json"
            incoming_root = temp_root / "incoming"
            client = FakeGitHubClient(
                {
                    ("repo_info", "anthropics", "anthropic-cookbook"): {"default_branch": "main"},
                    ("latest_commit", "anthropics", "anthropic-cookbook", "main"): {"sha": "abc123"},
                    ("commit", "anthropics", "anthropic-cookbook", "abc123"): {
                        "commit": {"author": {"date": "2026-07-29T12:00:00Z"}},
                        "files": [{"filename": "README.md", "status": "added", "additions": 10, "deletions": 0, "changes": 10}],
                    },
                    ("repo_info", "SWE-agent", "SWE-agent"): {"default_branch": "main"},
                    ("latest_commit", "SWE-agent", "SWE-agent", "main"): {"sha": "def456"},
                    ("commit", "SWE-agent", "SWE-agent", "def456"): {"commit": {"author": {"date": "2026-07-29T12:05:00Z"}}, "files": []},
                    ("repo_info", "Aider-AI", "aider"): {"default_branch": "main"},
                    ("latest_commit", "Aider-AI", "aider", "main"): {"sha": "ghi789"},
                    ("commit", "Aider-AI", "aider", "ghi789"): {"commit": {"author": {"date": "2026-07-29T12:10:00Z"}}, "files": []},
                    ("repo_info", "stanfordnlp", "dspy"): {"default_branch": "main"},
                    ("latest_commit", "stanfordnlp", "dspy", "main"): {"sha": "jkl012"},
                    ("commit", "stanfordnlp", "dspy", "jkl012"): {"commit": {"author": {"date": "2026-07-29T12:15:00Z"}}, "files": []},
                    ("repo_info", "OWASP", "CheatSheetSeries"): {"default_branch": "main"},
                    ("latest_commit", "OWASP", "CheatSheetSeries", "main"): {"sha": "mno345"},
                    ("commit", "OWASP", "CheatSheetSeries", "mno345"): {"commit": {"author": {"date": "2026-07-29T12:20:00Z"}}, "files": []},
                    ("repo_info", "microsoft", "api-guidelines"): {"default_branch": "main"},
                    ("latest_commit", "microsoft", "api-guidelines", "main"): {"sha": "pqr678"},
                    ("commit", "microsoft", "api-guidelines", "pqr678"): {"commit": {"author": {"date": "2026-07-29T12:25:00Z"}}, "files": []},
                    ("repo_info", "cosmicpython", "book"): {"default_branch": "main"},
                    ("latest_commit", "cosmicpython", "book", "main"): {"sha": "stu901"},
                    ("commit", "cosmicpython", "book", "stu901"): {"commit": {"author": {"date": "2026-07-29T12:30:00Z"}}, "files": []},
                }
            )
            summary = self.mod.collect(
                repo_root=temp_root,
                sources_path=temp_root / "sources" / "sources.yaml",
                state_path=state_path,
                incoming_root=incoming_root,
                github=client,
            )
            self.assertTrue(state_path.is_file())
            self.assertTrue(any(path.suffix == ".json" for path in incoming_root.rglob("*.json")))
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["sources"]["anthropics/anthropic-cookbook"]["last_seen_commit"], "abc123")
            self.assertEqual(summary["results"][0]["status"], "collected")

    def test_repeat_run_skips_duplicate_commit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            (temp_root / "sources").mkdir()
            (temp_root / "collector").mkdir()
            (temp_root / "sources" / "sources.yaml").write_text(
                "sources:\n  - name: Anthropic Cookbook\n    url: https://github.com/anthropics/anthropic-cookbook\n    category: Agent / LLM\n    priority: 1\n    description: Practical examples.\n    update_strategy: Review quarterly.\n",
                encoding="utf-8",
            )
            state_path = temp_root / "collector" / "state.json"
            incoming_root = temp_root / "incoming"
            client = FakeGitHubClient(
                {
                    ("repo_info", "anthropics", "anthropic-cookbook"): {"default_branch": "main"},
                    ("latest_commit", "anthropics", "anthropic-cookbook", "main"): {"sha": "abc123"},
                    ("commit", "anthropics", "anthropic-cookbook", "abc123"): {
                        "commit": {"author": {"date": "2026-07-29T12:00:00Z"}},
                        "files": [{"filename": "README.md", "status": "modified", "additions": 1, "deletions": 1, "changes": 2}],
                    },
                }
            )
            first = self.mod.collect(
                repo_root=temp_root,
                sources_path=temp_root / "sources" / "sources.yaml",
                state_path=state_path,
                incoming_root=incoming_root,
                github=client,
            )
            second = self.mod.collect(
                repo_root=temp_root,
                sources_path=temp_root / "sources" / "sources.yaml",
                state_path=state_path,
                incoming_root=incoming_root,
                github=client,
            )
            self.assertEqual(len(list(incoming_root.rglob("*.json"))), 1)
            self.assertEqual(first["results"][0]["status"], "collected")
            self.assertEqual(second["results"][0]["status"], "unchanged")

    def test_resume_after_stop_processes_new_commit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            (temp_root / "sources").mkdir()
            (temp_root / "collector").mkdir()
            (temp_root / "sources" / "sources.yaml").write_text(
                "sources:\n  - name: Anthropic Cookbook\n    url: https://github.com/anthropics/anthropic-cookbook\n    category: Agent / LLM\n    priority: 1\n    description: Practical examples.\n    update_strategy: Review quarterly.\n",
                encoding="utf-8",
            )
            state_path = temp_root / "collector" / "state.json"
            incoming_root = temp_root / "incoming"
            first_client = FakeGitHubClient(
                {
                    ("repo_info", "anthropics", "anthropic-cookbook"): {"default_branch": "main"},
                    ("latest_commit", "anthropics", "anthropic-cookbook", "main"): {"sha": "abc123"},
                    ("commit", "anthropics", "anthropic-cookbook", "abc123"): {
                        "commit": {"author": {"date": "2026-07-29T12:00:00Z"}},
                        "files": [{"filename": "README.md", "status": "modified", "additions": 1, "deletions": 1, "changes": 2}],
                    },
                }
            )
            second_client = FakeGitHubClient(
                {
                    ("repo_info", "anthropics", "anthropic-cookbook"): {"default_branch": "main"},
                    ("latest_commit", "anthropics", "anthropic-cookbook", "main"): {"sha": "def456"},
                    ("compare", "anthropics", "anthropic-cookbook", "abc123", "def456"): {
                        "commits": [{"sha": "def456"}],
                        "files": [{"filename": "docs/new.md", "status": "added", "additions": 3, "deletions": 0, "changes": 3}],
                    },
                    ("commit", "anthropics", "anthropic-cookbook", "def456"): {
                        "commit": {"author": {"date": "2026-07-29T13:00:00Z"}},
                        "files": [{"filename": "docs/new.md", "status": "added", "additions": 3, "deletions": 0, "changes": 3}],
                    },
                }
            )
            self.mod.collect(
                repo_root=temp_root,
                sources_path=temp_root / "sources" / "sources.yaml",
                state_path=state_path,
                incoming_root=incoming_root,
                github=first_client,
            )
            second = self.mod.collect(
                repo_root=temp_root,
                sources_path=temp_root / "sources" / "sources.yaml",
                state_path=state_path,
                incoming_root=incoming_root,
                github=second_client,
            )
            self.assertEqual(len(list(incoming_root.rglob("*.json"))), 2)
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["sources"]["anthropics/anthropic-cookbook"]["last_seen_commit"], "def456")
            self.assertEqual(second["results"][0]["status"], "collected")

    def test_source_error_is_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            (temp_root / "sources").mkdir()
            (temp_root / "collector").mkdir()
            (temp_root / "sources" / "sources.yaml").write_text(
                "sources:\n  - name: Anthropic Cookbook\n    url: https://github.com/anthropics/anthropic-cookbook\n    category: Agent / LLM\n    priority: 1\n    description: Practical examples.\n    update_strategy: Review quarterly.\n",
                encoding="utf-8",
            )
            state_path = temp_root / "collector" / "state.json"
            incoming_root = temp_root / "incoming"
            client = FakeGitHubClient(
                {
                    ("repo_info", "anthropics", "anthropic-cookbook"): RuntimeError("boom"),
                }
            )
            summary = self.mod.collect(
                repo_root=temp_root,
                sources_path=temp_root / "sources" / "sources.yaml",
                state_path=state_path,
                incoming_root=incoming_root,
                github=client,
            )
            self.assertTrue(state_path.is_file())
            self.assertEqual(summary["results"][0]["status"], "error")
            state = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(state["sources"]["anthropics/anthropic-cookbook"]["last_status"], "error")


if __name__ == "__main__":
    unittest.main()
