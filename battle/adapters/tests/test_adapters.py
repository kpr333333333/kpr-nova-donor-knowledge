from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_DIR = REPO_ROOT / "battle" / "adapters"
BATTLE_MODULE_PATH = REPO_ROOT / "battle" / "battle.py"


def load_package():
    init_path = MODULE_DIR / "__init__.py"
    spec = importlib.util.spec_from_file_location(
        "donor_battle_adapters",
        init_path,
        submodule_search_locations=[str(MODULE_DIR)],
    )
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_battle_module():
    battle_dir = REPO_ROOT / "battle"
    if str(battle_dir) not in sys.path:
        sys.path.insert(0, str(battle_dir))
    spec = importlib.util.spec_from_file_location("donor_battle", BATTLE_MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class AdapterContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pkg = load_package()
        self.battle = load_battle_module()

    def _build_card(self):
        return type(
            "Card",
            (),
            {
                "pattern": "architecture and workflow pattern",
                "description": "Useful donor knowledge",
                "why_useful_for_nova": "Useful for coding workflows",
                "related_areas": "architecture, patterns",
                "risks": "Low risk",
                "source_url": "https://github.com/example/repo",
                "commit": "abc123",
            },
        )()

    def test_all_adapters_share_common_interface(self) -> None:
        runtime = self.pkg.BattleRuntimeConfig()
        adapters = [
            self.pkg.build_adapter("mock", settings=runtime),
            self.pkg.build_adapter("kimi", settings=runtime),
            self.pkg.build_adapter("deepseek", settings=runtime),
            self.pkg.build_adapter("qwen", settings=runtime),
        ]
        for adapter in adapters:
            self.assertTrue(hasattr(adapter, "evaluate"))
            self.assertTrue(hasattr(adapter, "name"))
            self.assertTrue(hasattr(adapter, "provider"))
            self.assertTrue(hasattr(adapter, "model_name"))

    def test_mock_remains_working(self) -> None:
        runtime = self.pkg.BattleRuntimeConfig(enabled_adapters=["mock"])
        adapter = self.pkg.build_adapter("mock", settings=runtime)
        request = self.pkg.EvaluationRequest(self._build_card(), {"source": "example"}, self.pkg.EvaluationCriteria())
        result = adapter.evaluate(request)
        self.assertEqual(result.model, "mock")
        self.assertEqual(result.provider, "mock")
        self.assertIn(result.verdict, {"PASS", "WARN", "REJECT"})
        self.assertTrue(result.timestamp)

    def test_config_reads(self) -> None:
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
            runtime = self.battle.load_runtime_config(config_path)
            self.assertEqual(runtime.enabled_adapters, ["kimi", "deepseek"])
            self.assertEqual(runtime.model_names["kimi"], "kimi-k2")
            self.assertEqual(runtime.timeout_seconds, 45)
            self.assertEqual(runtime.fallback_policy["mode"], "mock")


if __name__ == "__main__":
    unittest.main()
