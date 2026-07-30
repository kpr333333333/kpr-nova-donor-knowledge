from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


DEFAULT_PIPELINE_STAGES: tuple[str, ...] = (
    "sources",
    "collector",
    "incoming",
    "extractor",
    "candidates",
    "review",
    "battle",
)


@dataclass(frozen=True)
class RuntimeConfig:
    repo_root: Path
    runtime_dir: Path
    state_path: Path
    log_dir: Path
    provider_dir: Path
    provider_name: str = "google-ai-studio"
    provider_config_path: Path | None = None
    provider_log_path: Path | None = None
    provider_cache_namespace: str = "google-ai-studio"
    scheduler_mode: str = "manual_run"
    future_scheduler_mode: str = "future_scheduled_run"
    pipeline_stages: tuple[str, ...] = DEFAULT_PIPELINE_STAGES

    def stage_index(self, stage_name: str) -> int:
        try:
            return self.pipeline_stages.index(stage_name)
        except ValueError as exc:
            raise ValueError(f"Unknown pipeline stage: {stage_name}") from exc


def build_default_runtime_config(repo_root: Path) -> RuntimeConfig:
    repo_root = repo_root.resolve()
    runtime_dir = repo_root / "runtime"
    log_dir = runtime_dir / "logs"
    provider_dir = runtime_dir / "providers"
    return RuntimeConfig(
        repo_root=repo_root,
        runtime_dir=runtime_dir,
        state_path=runtime_dir / "state.json",
        log_dir=log_dir,
        provider_dir=provider_dir,
        provider_config_path=runtime_dir / "provider.google-ai-studio.yaml",
        provider_log_path=log_dir / "providers" / "google-ai-studio.log",
    )


def load_runtime_config(data: Mapping[str, Any], repo_root: Path) -> RuntimeConfig:
    runtime = data.get("runtime", {}) if isinstance(data, Mapping) else {}
    scheduler = data.get("scheduler", {}) if isinstance(data, Mapping) else {}
    provider = data.get("google_ai_studio", {}) if isinstance(data, Mapping) else {}

    base = build_default_runtime_config(repo_root)
    pipeline = data.get("pipeline", {}) if isinstance(data, Mapping) else {}
    stages = pipeline.get("stages", base.pipeline_stages) if isinstance(pipeline, Mapping) else base.pipeline_stages
    if isinstance(stages, list):
        stages = tuple(str(stage) for stage in stages)

    runtime_dir = Path(runtime.get("base_dir", base.runtime_dir)) if isinstance(runtime, Mapping) else base.runtime_dir
    if not runtime_dir.is_absolute():
        runtime_dir = repo_root / runtime_dir

    log_dir = Path(runtime.get("log_dir", base.log_dir)) if isinstance(runtime, Mapping) else base.log_dir
    if not log_dir.is_absolute():
        log_dir = repo_root / log_dir

    provider_config_path = Path(provider.get("config_file", base.provider_config_path)) if isinstance(provider, Mapping) else base.provider_config_path
    if provider_config_path is not None and not provider_config_path.is_absolute():
        provider_config_path = repo_root / provider_config_path

    provider_log_path = Path(provider.get("log_file", base.provider_log_path)) if isinstance(provider, Mapping) else base.provider_log_path
    if provider_log_path is not None and not provider_log_path.is_absolute():
        provider_log_path = repo_root / provider_log_path

    return RuntimeConfig(
        repo_root=repo_root.resolve(),
        runtime_dir=runtime_dir.resolve(),
        state_path=(runtime_dir / "state.json").resolve(),
        log_dir=log_dir.resolve(),
        provider_dir=(runtime_dir / "providers").resolve(),
        provider_name=str(provider.get("provider_name", base.provider_name)) if isinstance(provider, Mapping) else base.provider_name,
        provider_config_path=provider_config_path.resolve() if provider_config_path is not None else None,
        provider_log_path=provider_log_path.resolve() if provider_log_path is not None else None,
        provider_cache_namespace=str(provider.get("cache_namespace", base.provider_cache_namespace)) if isinstance(provider, Mapping) else base.provider_cache_namespace,
        scheduler_mode=str(scheduler.get("mode", base.scheduler_mode)) if isinstance(scheduler, Mapping) else base.scheduler_mode,
        future_scheduler_mode=str(scheduler.get("future_mode", base.future_scheduler_mode)) if isinstance(scheduler, Mapping) else base.future_scheduler_mode,
        pipeline_stages=stages if isinstance(stages, tuple) else tuple(str(stage) for stage in stages),
    )
