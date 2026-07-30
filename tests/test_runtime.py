from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import sys


REPO_ROOT = Path(__file__).resolve().parents[1]

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from runtime.config import build_default_runtime_config  # noqa: E402
from runtime.logger import create_runtime_logger  # noqa: E402
from runtime.providers.base import ProviderBase  # noqa: E402
from runtime.runner import RuntimeRunner  # noqa: E402
from runtime.scheduler import RuntimeScheduler  # noqa: E402
from runtime.stages.battle import BattleStageAdapter  # noqa: E402
from runtime.stages.collector import CollectorStageAdapter  # noqa: E402
from runtime.stages.extractor import ExtractorStageAdapter  # noqa: E402
from runtime.stages.review import ReviewStageAdapter  # noqa: E402
from runtime.stages.base import StageAdapter, StageExecutionContext, StageResult, utc_now  # noqa: E402
from runtime.state import RuntimeState, RuntimeStateStore  # noqa: E402


class DummyProvider(ProviderBase):
    provider_name = "dummy-provider"

    def execute(self, payload):
        return {
            "provider": self.provider_name,
            "status": "placeholder",
            "payload": dict(payload),
        }


class RecordingStateStore(RuntimeStateStore):
    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.snapshots: list[RuntimeState] = []

    def save(self, state: RuntimeState) -> None:
        self.snapshots.append(RuntimeState.from_dict(state.to_dict()))
        super().save(state)


class RecordingStageAdapter(StageAdapter):
    def __init__(self, stage_name: str, *, recovery_point: str, call_log: list[str], status: str = "complete") -> None:
        self.stage_name = stage_name
        self._recovery_point = recovery_point
        self._call_log = call_log
        self._status = status

    def execute(self, context: StageExecutionContext) -> StageResult:
        self._call_log.append(context.stage_name)
        stamp = utc_now()
        return StageResult(
            stage_name=self.stage_name,
            status=self._status,
            started_at=stamp,
            finished_at=stamp,
            recovery_point=self._recovery_point,
            details={
                "stage": self.stage_name,
                "mode": context.mode,
                "workdir": str(context.workdir),
            },
        )


class RuntimeTests(unittest.TestCase):
    def test_state_save_and_load(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            state_path = temp_root / "runtime" / "state.json"
            store = RuntimeStateStore(state_path)
            state = RuntimeState(
                pipeline_status="running",
                current_stage="collector",
                executed_steps=[
                    {
                        "stage": "collector",
                        "status": "complete",
                        "pipeline_status": "running",
                        "started_at": "2026-07-29T10:00:00Z",
                        "finished_at": "2026-07-29T10:00:01Z",
                        "timestamp": "2026-07-29T10:00:01Z",
                        "recovery_point": "extractor",
                        "details": {},
                        "message": "",
                        "verdict": "",
                        "available": True,
                        "error": "",
                    }
                ],
                errors=[{"stage": "collector", "message": "retry", "timestamp": "2026-07-29T10:00:01Z", "details": {}}],
                timestamp="2026-07-29T10:00:02Z",
                recovery_point="extractor",
                history={"events": [{"event_type": "stage_started", "stage": "collector"}]},
            )
            store.save(state)
            loaded = store.load()
            self.assertEqual(loaded.pipeline_status, "running")
            self.assertEqual(loaded.current_stage, "collector")
            self.assertEqual(loaded.recovery_point, "extractor")
            self.assertEqual(len(loaded.executed_steps), 1)
            self.assertEqual(len(loaded.errors), 1)
            self.assertEqual(loaded.history["events"][0]["event_type"], "stage_started")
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

    def test_stage_adapters_accept_injected_callables(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            repo_root = temp_root / "repo"
            repo_root.mkdir(parents=True, exist_ok=True)
            config = build_default_runtime_config(repo_root)
            state = RuntimeState()
            collector_calls: list[dict[str, object]] = []
            extractor_calls: list[object] = []
            review_calls: list[object] = []
            battle_calls: list[object] = []

            collector = CollectorStageAdapter(
                collector_fn=lambda **kwargs: collector_calls.append(kwargs) or {
                    "results": [{"status": "collected"}],
                    "updated_at": "2026-07-29T10:00:00Z",
                    "incoming_root": str(repo_root / "incoming"),
                }
            )
            extractor = ExtractorStageAdapter(
                extractor_fn=lambda config: extractor_calls.append(config) or {
                    "processed_count": 1,
                    "skipped_count": 0,
                    "error_count": 0,
                    "updated_at": "2026-07-29T10:00:00Z",
                    "candidates_root": str(repo_root / "candidates"),
                },
                config_loader=lambda config_path, repo_root=None: SimpleNamespace(config_path=config_path, repo_root=repo_root),
            )
            review = ReviewStageAdapter(
                review_fn=lambda config: review_calls.append(config) or {
                    "results": [{"status": "queued"}],
                    "updated_at": "2026-07-29T10:00:00Z",
                    "manifest_path": str(repo_root / "review" / "manifest.yaml"),
                },
                config_loader=lambda repo_root, review_root=None, candidates_root=None: SimpleNamespace(
                    repo_root=repo_root,
                    review_root=review_root,
                    candidates_root=candidates_root,
                ),
            )
            battle = BattleStageAdapter(
                battle_fn=lambda config: battle_calls.append(config) or {
                    "results": [{"status": "evaluated"}],
                    "updated_at": "2026-07-29T10:00:00Z",
                    "reports_root": str(repo_root / "battle" / "reports"),
                    "runtime": {"mode": "mock"},
                },
                module_loader=lambda root: SimpleNamespace(
                    load_config=lambda repo_root: {"repo_root": str(repo_root), "battle_root": str(root / "battle")},
                ),
            )

            collector_result = collector.execute(
                StageExecutionContext(
                    repo_root=repo_root,
                    runtime_config=config,
                    state=state,
                    stage_name="collector",
                    stage_index=0,
                    mode="real",
                    workdir=config.stage_workdir("collector"),
                    timeout_seconds=1,
                )
            )
            extractor_result = extractor.execute(
                StageExecutionContext(
                    repo_root=repo_root,
                    runtime_config=config,
                    state=state,
                    stage_name="extractor",
                    stage_index=1,
                    mode="real",
                    workdir=config.stage_workdir("extractor"),
                    timeout_seconds=1,
                )
            )
            review_result = review.execute(
                StageExecutionContext(
                    repo_root=repo_root,
                    runtime_config=config,
                    state=state,
                    stage_name="review",
                    stage_index=2,
                    mode="real",
                    workdir=config.stage_workdir("review"),
                    timeout_seconds=1,
                )
            )
            battle_result = battle.execute(
                StageExecutionContext(
                    repo_root=repo_root,
                    runtime_config=config,
                    state=state,
                    stage_name="battle",
                    stage_index=3,
                    mode="real",
                    workdir=config.stage_workdir("battle"),
                    timeout_seconds=1,
                )
            )
            self.assertEqual(collector_result.status, "complete")
            self.assertEqual(extractor_result.status, "complete")
            self.assertEqual(review_result.status, "complete")
            self.assertEqual(battle_result.status, "complete")
            self.assertEqual(len(collector_calls), 1)
            self.assertEqual(len(extractor_calls), 1)
            self.assertEqual(len(review_calls), 1)
            self.assertEqual(len(battle_calls), 1)

    def test_runner_executes_full_fake_chain_and_saves_before_after_each_stage(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = replace(
                build_default_runtime_config(temp_root),
                enabled_stages=("collector", "extractor", "review", "battle"),
                stage_modes={"collector": "real", "extractor": "real", "review": "real", "battle": "real"},
            )
            store = RecordingStateStore(config.state_path)
            logger = create_runtime_logger(config.log_dir)
            call_log: list[str] = []
            try:
                runner = RuntimeRunner(
                    config=config,
                    state_store=store,
                    runtime_logger=logger,
                    stage_adapters={
                        "collector": RecordingStageAdapter("collector", recovery_point="extractor", call_log=call_log),
                        "extractor": RecordingStageAdapter("extractor", recovery_point="review", call_log=call_log),
                        "review": RecordingStageAdapter("review", recovery_point="battle", call_log=call_log),
                        "battle": RecordingStageAdapter("battle", recovery_point="complete", call_log=call_log),
                    },
                )

                summary = runner.run()

                self.assertEqual(summary["status"], "complete")
                self.assertEqual(summary["recovery_point"], "complete")
                self.assertEqual(call_log, ["collector", "extractor", "review", "battle"])
                self.assertEqual(len(summary["executed_steps"]), 4)
                self.assertEqual([step["stage"] for step in summary["executed_steps"]], ["collector", "extractor", "review", "battle"])
                self.assertEqual([step["status"] for step in summary["executed_steps"]], ["complete", "complete", "complete", "complete"])
                self.assertEqual(len(store.snapshots), 8)
                events = [snapshot.history["events"][-1]["event_type"] for snapshot in store.snapshots if snapshot.history.get("events")]
                self.assertEqual(
                    events,
                    [
                        "stage_started",
                        "stage_finished",
                        "stage_started",
                        "stage_finished",
                        "stage_started",
                        "stage_finished",
                        "stage_started",
                        "stage_finished",
                    ],
                )
                final_state = store.load()
                self.assertEqual(final_state.pipeline_status, "complete")
                self.assertEqual(final_state.current_stage, "battle")
                self.assertEqual(final_state.recovery_point, "complete")
            finally:
                logger.close()

    def test_runner_resumes_without_repeating_completed_stage(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = replace(
                build_default_runtime_config(temp_root),
                enabled_stages=("collector", "extractor", "review", "battle"),
                stage_modes={"collector": "real", "extractor": "real", "review": "real", "battle": "real"},
            )
            store = RecordingStateStore(config.state_path)
            logger = create_runtime_logger(config.log_dir)
            call_log: list[str] = []
            try:
                store.save(
                    RuntimeState(
                        pipeline_status="running",
                        current_stage="collector",
                        executed_steps=[
                            {
                                "stage": "collector",
                                "status": "complete",
                                "pipeline_status": "running",
                                "started_at": "2026-07-29T09:00:00Z",
                                "finished_at": "2026-07-29T09:00:01Z",
                                "timestamp": "2026-07-29T09:00:01Z",
                                "recovery_point": "extractor",
                                "details": {},
                                "message": "",
                                "verdict": "",
                                "available": True,
                                "error": "",
                            }
                        ],
                        recovery_point="extractor",
                        timestamp="2026-07-29T09:00:01Z",
                    )
                )
                runner = RuntimeRunner(
                    config=config,
                    state_store=store,
                    runtime_logger=logger,
                    stage_adapters={
                        "collector": RecordingStageAdapter("collector", recovery_point="extractor", call_log=call_log),
                        "extractor": RecordingStageAdapter("extractor", recovery_point="review", call_log=call_log),
                        "review": RecordingStageAdapter("review", recovery_point="battle", call_log=call_log),
                        "battle": RecordingStageAdapter("battle", recovery_point="complete", call_log=call_log),
                    },
                )

                summary = runner.run()

                self.assertEqual(summary["status"], "complete")
                self.assertEqual(call_log, ["extractor", "review", "battle"])
                self.assertEqual(summary["executed_steps"][0]["stage"], "collector")
                self.assertEqual(len(summary["executed_steps"]), 4)
                self.assertEqual(store.load().recovery_point, "complete")
            finally:
                logger.close()

    def test_runner_waits_for_battle_when_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            config = build_default_runtime_config(temp_root)
            store = RecordingStateStore(config.state_path)
            logger = create_runtime_logger(config.log_dir)
            call_log: list[str] = []
            try:
                runner = RuntimeRunner(
                    config=config,
                    state_store=store,
                    runtime_logger=logger,
                    stage_adapters={
                        "collector": RecordingStageAdapter("collector", recovery_point="extractor", call_log=call_log),
                        "extractor": RecordingStageAdapter("extractor", recovery_point="review", call_log=call_log),
                        "review": RecordingStageAdapter("review", recovery_point="battle", call_log=call_log),
                        "battle": RecordingStageAdapter("battle", recovery_point="complete", call_log=call_log),
                    },
                )

                summary = runner.run()

                self.assertEqual(summary["status"], "waiting_for_battle")
                self.assertEqual(summary["pipeline_status"], "waiting_for_battle")
                self.assertEqual(call_log, ["collector", "extractor", "review"])
                self.assertEqual(summary["executed_steps"][-1]["stage"], "battle")
                self.assertEqual(summary["executed_steps"][-1]["status"], "waiting_for_battle")
                self.assertEqual(summary["executed_steps"][-1]["verdict"], "WARN — BATTLE_NOT_AVAILABLE")
                self.assertFalse(summary["executed_steps"][-1]["available"])
            finally:
                logger.close()


if __name__ == "__main__":
    unittest.main()
