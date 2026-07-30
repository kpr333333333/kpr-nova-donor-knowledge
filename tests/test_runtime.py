from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from runtime.config import build_default_runtime_config  # noqa: E402
from runtime.logger import create_runtime_logger  # noqa: E402
from runtime.providers.base import ProviderBase  # noqa: E402
from runtime.runner import RuntimeRunner  # noqa: E402
from runtime.scheduler import RuntimeScheduler  # noqa: E402
from runtime.state import RuntimeState, RuntimeStateStore  # noqa: E402


class DummyProvider(ProviderBase):
    provider_name = "dummy-provider"

    def execute(self, payload):
        return {
            "provider": self.provider_name,
            "status": "placeholder",
            "payload": dict(payload),
        }


class RuntimeTests(unittest.TestCase):
    def test_state_save_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            state_path = temp_root / "runtime" / "state.json"
            store = RuntimeStateStore(state_path)
            state = RuntimeState(
                pipeline_status="running",
                current_stage="collector",
                executed_steps=[{"stage": "sources", "status": "ok", "timestamp": "2026-07-29T10:00:00Z", "details": {}}],
                errors=[{"stage": "sources", "message": "retry", "timestamp": "2026-07-29T10:00:01Z", "details": {}}],
                timestamp="2026-07-29T10:00:02Z",
                recovery_point="incoming",
            )
            store.save(state)
            loaded = store.load()
            self.assertEqual(loaded.pipeline_status, "running")
            self.assertEqual(loaded.current_stage, "collector")
            self.assertEqual(loaded.recovery_point, "incoming")
            self.assertEqual(len(loaded.executed_steps), 1)
            self.assertEqual(len(loaded.errors), 1)
            self.assertTrue(state_path.is_file())

    def test_logger_creation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            runtime_logger = create_runtime_logger(temp_root / "runtime" / "logs")
            try:
                runtime_logger.run_started(state={"pipeline_status": "running"})
                runtime_logger.run_finished(state={"pipeline_status": "complete"})
                self.assertTrue(runtime_logger.log_path.is_file())
                text = runtime_logger.log_path.read_text(encoding="utf-8")
                self.assertIn("logger initialized", text)
                self.assertIn("runtime run started", text)
            finally:
                runtime_logger.close()

    def test_provider_interface(self) -> None:
        provider = DummyProvider()
        health = provider.health_check()
        payload = provider.execute({"alpha": 1})
        self.assertEqual(provider.name, "dummy-provider")
        self.assertTrue(health.ok)
        self.assertEqual(health.provider_name, "dummy-provider")
        self.assertEqual(payload["status"], "placeholder")

    def test_scheduler_interface(self) -> None:
        scheduler = RuntimeScheduler()

        class DummyRunner:
            def __init__(self) -> None:
                self.calls = 0

            def run(self) -> dict[str, object]:
                self.calls += 1
                return {"status": "complete", "calls": self.calls}

        runner = DummyRunner()
        manual = scheduler.manual_run(runner)
        future = scheduler.future_scheduled_run(scheduled_for="2026-07-30T09:00:00Z", metadata={"mode": "mock"})
        self.assertEqual(manual["status"], "completed")
        self.assertEqual(manual["result"]["status"], "complete")
        self.assertEqual(future.mode, "future_scheduled_run")
        self.assertEqual(future.status, "planned")

    def test_runner_start_and_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = build_default_runtime_config(temp_root)
            store = RuntimeStateStore(config.state_path)
            logger = create_runtime_logger(config.log_dir)
            try:
                runner = RuntimeRunner(config=config, state_store=store, runtime_logger=logger)

                initial_state = RuntimeState(
                    pipeline_status="running",
                    current_stage="collector",
                    executed_steps=[
                        {"stage": "sources", "status": "ok", "timestamp": "2026-07-29T09:00:00Z", "details": {}},
                        {"stage": "collector", "status": "ok", "timestamp": "2026-07-29T09:01:00Z", "details": {}},
                    ],
                    recovery_point="incoming",
                    timestamp="2026-07-29T09:01:00Z",
                )
                store.save(initial_state)

                summary = runner.run()
                self.assertEqual(summary["status"], "complete")
                self.assertEqual(summary["recovery_point"], "complete")
                self.assertGreaterEqual(len(summary["executed_steps"]), len(config.pipeline_stages))
                final_state = store.load()
                self.assertEqual(final_state.pipeline_status, "complete")
                self.assertEqual(final_state.current_stage, "battle")
                self.assertEqual(final_state.recovery_point, "complete")
            finally:
                logger.close()


if __name__ == "__main__":
    unittest.main()
