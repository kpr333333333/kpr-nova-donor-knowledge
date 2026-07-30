from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


DEFAULT_PIPELINE_STAGES: tuple[str, ...] = (
    "collector",
    "extractor",
    "review",
    "battle",
)
DEFAULT_ENABLED_STAGES: tuple[str, ...] = ("collector", "extractor", "review")
DEFAULT_STAGE_MODES: dict[str, str] = {
    "collector": "real",
    "extractor": "real",
    "review": "real",
    "battle": "mock",
}


@dataclass(frozen=True)
class RuntimeConfig:
    repo_root: Path
    runtime_dir: Path
    state_path: Path
    log_dir: Path
    provider_dir: Path
    provider_name: str = "google-ai-studio"
    provider_enabled: bool = False
    provider_model: str = "gemini-3.6-flash"
    provider_endpoint: str = "https://generativelanguage.googleapis.com/v1beta/interactions"
    provider_timeout_seconds: int = 60
    provider_config_path: Path | None = None
    provider_log_path: Path | None = None
    provider_cache_namespace: str = "google-ai-studio"
    scheduler_mode: str = "manual_run"
    future_scheduler_mode: str = "future_scheduled_run"
    pipeline_stages: tuple[str, ...] = DEFAULT_PIPELINE_STAGES
    enabled_stages: tuple[str, ...] = DEFAULT_ENABLED_STAGES
    stage_modes: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_STAGE_MODES))
    stage_timeout_seconds: int = 300
    stage_work_root: Path | None = None
    stage_workdirs: dict[str, Path] = field(default_factory=dict)

    def stage_index(self, stage_name: str) -> int:
        try:
            return self.pipeline_stages.index(stage_name)
        except ValueError as exc:
            raise ValueError(f"Unknown pipeline stage: {stage_name}") from exc

    def is_stage_enabled(self, stage_name: str) -> bool:
        return stage_name in self.enabled_stages

    def stage_mode(self, stage_name: str) -> str:
        return self.stage_modes.get(stage_name, "real")

    def stage_workdir(self, stage_name: str) -> Path:
        if stage_name in self.stage_workdirs:
            return self.stage_workdirs[stage_name]
        if self.stage_work_root is not None:
            return self.stage_work_root / stage_name
        return self.runtime_dir / "work" / stage_name


def _stage_workdirs(stage_work_root: Path, stages: tuple[str, ...]) -> dict[str, Path]:
    return {stage: stage_work_root / stage for stage in stages}


def build_default_runtime_config(repo_root: Path) -> RuntimeConfig:
    repo_root = repo_root.resolve()
    runtime_dir = repo_root / "runtime"
    log_dir = runtime_dir / "logs"
    provider_dir = runtime_dir / "providers"
    stage_work_root = runtime_dir / "work"
    enabled_stages = DEFAULT_ENABLED_STAGES
    stage_modes = dict(DEFAULT_STAGE_MODES)
    stage_workdirs = _stage_workdirs(stage_work_root, DEFAULT_PIPELINE_STAGES)
    return RuntimeConfig(
        repo_root=repo_root,
        runtime_dir=runtime_dir,
        state_path=runtime_dir / "state.json",
        log_dir=log_dir,
        provider_dir=provider_dir,
        provider_enabled=False,
        provider_model="gemini-3.6-flash",
        provider_endpoint="https://generativelanguage.googleapis.com/v1beta/interactions",
        provider_timeout_seconds=60,
        provider_config_path=runtime_dir / "provider.google-ai-studio.yaml",
        provider_log_path=log_dir / "providers" / "google-ai-studio.log",
        enabled_stages=enabled_stages,
        stage_modes=stage_modes,
        stage_timeout_seconds=300,
        stage_work_root=stage_work_root,
        stage_workdirs=stage_workdirs,
    )


def _resolve_repo_path(repo_root: Path, value: Any, fallback: Path) -> Path:
    candidate = Path(value) if value is not None else fallback
    return candidate if candidate.is_absolute() else (repo_root / candidate)


def _parse_stage_modes(raw_stages: Mapping[str, Any] | None, base_modes: Mapping[str, str]) -> dict[str, str]:
    stage_modes = dict(base_modes)
    if not isinstance(raw_stages, Mapping):
        return stage_modes
    for stage_name, stage_value in raw_stages.items():
        mode = None
        enabled = None
        if isinstance(stage_value, Mapping):
            mode = stage_value.get("mode")
            enabled = stage_value.get("enabled")
        elif isinstance(stage_value, str):
            mode = stage_value
        if stage_name not in stage_modes:
            stage_modes[str(stage_name)] = "real"
        if mode is not None:
            stage_modes[str(stage_name)] = str(mode)
        if enabled is False:
            stage_modes[str(stage_name)] = "disabled"
    return stage_modes


def _parse_enabled_stages(
    *,
    pipeline: Mapping[str, Any] | None,
    runtime: Mapping[str, Any] | None,
    fallback: tuple[str, ...],
) -> tuple[str, ...]:
    for section in (pipeline, runtime):
        if not isinstance(section, Mapping):
            continue
        enabled = section.get("enabled_stages")
        if isinstance(enabled, list) and enabled:
            return tuple(str(stage) for stage in enabled)
    return fallback


def _parse_enabled_stages_from_stage_policy(
    *,
    stages: tuple[str, ...],
    stage_policy: Mapping[str, Any] | None,
    fallback: tuple[str, ...],
) -> tuple[str, ...]:
    if not isinstance(stage_policy, Mapping) or not stage_policy:
        return fallback
    explicit_enabled = False
    enabled: list[str] = []
    for stage in stages:
        entry = stage_policy.get(stage)
        if isinstance(entry, Mapping) and "enabled" in entry:
            explicit_enabled = True
            if entry.get("enabled") and str(entry.get("mode", "")).lower() != "disabled":
                enabled.append(stage)
            continue
        if stage in fallback:
            enabled.append(stage)
    return tuple(enabled) if explicit_enabled else fallback


def load_runtime_config(data: Mapping[str, Any], repo_root: Path) -> RuntimeConfig:
    runtime = data.get("runtime", {}) if isinstance(data, Mapping) else {}
    scheduler = data.get("scheduler", {}) if isinstance(data, Mapping) else {}
    provider = data.get("google_ai_studio", {}) if isinstance(data, Mapping) else {}

    base = build_default_runtime_config(repo_root)
    pipeline = data.get("pipeline", {}) if isinstance(data, Mapping) else {}
    stages = pipeline.get("stages", base.pipeline_stages) if isinstance(pipeline, Mapping) else base.pipeline_stages
    if isinstance(stages, list):
        stages = tuple(str(stage) for stage in stages)

    runtime_dir = _resolve_repo_path(repo_root, runtime.get("base_dir", base.runtime_dir), base.runtime_dir) if isinstance(runtime, Mapping) else base.runtime_dir

    log_dir = _resolve_repo_path(repo_root, runtime.get("log_dir", base.log_dir), base.log_dir) if isinstance(runtime, Mapping) else base.log_dir

    provider_config_path = _resolve_repo_path(repo_root, provider.get("config_file", base.provider_config_path), base.provider_config_path or (runtime_dir / "provider.google-ai-studio.yaml")) if isinstance(provider, Mapping) else base.provider_config_path

    provider_log_path = _resolve_repo_path(repo_root, provider.get("log_file", base.provider_log_path), base.provider_log_path or (log_dir / "providers" / "google-ai-studio.log")) if isinstance(provider, Mapping) else base.provider_log_path

    provider_enabled = bool(provider.get("enabled", base.provider_enabled)) if isinstance(provider, Mapping) else base.provider_enabled
    provider_model = str(provider.get("model", base.provider_model)) if isinstance(provider, Mapping) else base.provider_model
    provider_endpoint = str(provider.get("endpoint", base.provider_endpoint)) if isinstance(provider, Mapping) else base.provider_endpoint
    provider_timeout_value = provider.get("timeout_seconds", base.provider_timeout_seconds) if isinstance(provider, Mapping) else base.provider_timeout_seconds
    try:
        provider_timeout_seconds = int(provider_timeout_value)
    except (TypeError, ValueError):
        provider_timeout_seconds = base.provider_timeout_seconds

    stage_work_root = _resolve_repo_path(repo_root, runtime.get("stage_work_root", base.stage_work_root or (runtime_dir / "work")), base.stage_work_root or (runtime_dir / "work")) if isinstance(runtime, Mapping) else (base.stage_work_root or (runtime_dir / "work"))
    stage_policy = data.get("stages", {}) if isinstance(data, Mapping) else {}
    stage_modes = _parse_stage_modes(stage_policy, base.stage_modes)
    enabled_stages = _parse_enabled_stages_from_stage_policy(
        stages=stages if isinstance(stages, tuple) else tuple(str(stage) for stage in stages),
        stage_policy=stage_policy if isinstance(stage_policy, Mapping) else None,
        fallback=_parse_enabled_stages(
            pipeline=pipeline if isinstance(pipeline, Mapping) else None,
            runtime=runtime if isinstance(runtime, Mapping) else None,
            fallback=base.enabled_stages,
        ),
    )
    timeout_value = runtime.get("stage_timeout_seconds", base.stage_timeout_seconds) if isinstance(runtime, Mapping) else base.stage_timeout_seconds
    try:
        stage_timeout_seconds = int(timeout_value)
    except (TypeError, ValueError):
        stage_timeout_seconds = base.stage_timeout_seconds

    stage_workdirs = _stage_workdirs(stage_work_root.resolve(), tuple(str(stage) for stage in stages))

    return RuntimeConfig(
        repo_root=repo_root.resolve(),
        runtime_dir=runtime_dir.resolve(),
        state_path=(runtime_dir / "state.json").resolve(),
        log_dir=log_dir.resolve(),
        provider_dir=(runtime_dir / "providers").resolve(),
        provider_name=str(provider.get("provider_name", base.provider_name)) if isinstance(provider, Mapping) else base.provider_name,
        provider_enabled=provider_enabled,
        provider_model=provider_model,
        provider_endpoint=provider_endpoint,
        provider_timeout_seconds=provider_timeout_seconds,
        provider_config_path=provider_config_path.resolve() if provider_config_path is not None else None,
        provider_log_path=provider_log_path.resolve() if provider_log_path is not None else None,
        provider_cache_namespace=str(provider.get("cache_namespace", base.provider_cache_namespace)) if isinstance(provider, Mapping) else base.provider_cache_namespace,
        scheduler_mode=str(scheduler.get("mode", base.scheduler_mode)) if isinstance(scheduler, Mapping) else base.scheduler_mode,
        future_scheduler_mode=str(scheduler.get("future_mode", base.future_scheduler_mode)) if isinstance(scheduler, Mapping) else base.future_scheduler_mode,
        pipeline_stages=stages if isinstance(stages, tuple) else tuple(str(stage) for stage in stages),
        enabled_stages=enabled_stages,
        stage_modes=stage_modes,
        stage_timeout_seconds=stage_timeout_seconds,
        stage_work_root=stage_work_root.resolve(),
        stage_workdirs=stage_workdirs,
    )
