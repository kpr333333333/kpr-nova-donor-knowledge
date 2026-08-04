# Phase 7 Station Inventory

task_id: `kpr-nova-donor-phase7-station-recovery-v1`
checkpoint: `1`
status: `READY_FOR_RECOVERY_LAYER_BUILD_APPROVAL`
date: `2026-08-03`

## Scope Covered

This inventory is read-only. It captures the currently observable station and console surfaces needed before building a recovery layer.

## Observed Live Surfaces

### Bridge

- Listener present on `127.0.0.1:8787`
- Owning process: `PID 8652`
- Executable: `python.exe`
- Command line: `python.exe -u Bridge/api_stub/start_bridge_explicit.py`
- Creation time: `2026-08-03T11:05:09.088072-04:00`
- Unauthenticated `GET http://127.0.0.1:8787/v1/status` returned `401 Unauthorized`

### Public Station Mirror

Read-only public status bundle is present under:

- `Public_Status/INDEX.md`
- `Public_Status/LAST_RUN.md`
- `Public_Status/KPR_STATION_STATUS.md`
- `Public_Status/KPR_BRIDGE_STATUS.md`
- `Public_Status/KPR_CONTROLLER_CARD.json`
- `Public_Status/KPR_LIVE_EXECUTION_STATUS.json`
- `Public_Status/KPR_AGENT_STATUS.json`
- `Public_Status/KPR_TASK_QUEUE_STATUS.md`
- `Public_Status/KPR_PROVIDER_STATUS.md`
- `Public_Status/KPR_RECOVERY_STATUS.md`
- `Public_Status/KPR_ERRORS_AND_BLOCKERS.md`

### FreeLLMAPI Console Surface

The FreeLLMAPI repository exists at:

- `freellmapi/`

Observed entrypoints and packaging:

- `package.json` defines workspace apps for `shared`, `server`, and `client`
- `desktop/package.json` defines a desktop app named `freellmapi-desktop`
- `start-freellmapi-dashboard.ps1` starts the dashboard on `http://127.0.0.1:3001`
- `README.md` documents the dashboard, desktop app, OpenAI-compatible `/v1` API, and provider/router surface
- `freeapi.station.json` is present but currently empty

### Donor Runtime Layer

The live donor repository exists at:

- `kpr-nova-donor-knowledge/`

Observed runtime files:

- `runtime/README.md`
- `runtime/architecture.md`
- `runtime/config.example.yaml`
- `runtime/recovery.md`
- `runtime/limits.md`
- `runtime/audit_report.md`
- `runtime/state.json`
- `runtime/runner.py`
- `runtime/scheduler.py`
- `runtime/state.py`
- `runtime/logger.py`
- `runtime/config.py`
- `runtime/control_api.py`
- `runtime/evidence.py`

Current git state:

- branch: `feature/phase2-source-catalog-coverage-v1`
- HEAD: `e00cb83387da436d9730d2657d5c97c8dafe5cb3`
- tracked worktree is dirty in runtime files
- untracked runtime and report artifacts are present

## Current Station Readiness

### Readiness Snapshot

- Bridge listener: present
- Bridge authenticated read path: not confirmed in this checkpoint
- Controller card: present, but cleared to `task_id: none`
- Live execution: present, but inactive
- Agent status: present, but inactive
- Task queue: present, but mirrors an older completed task
- Provider status: present
- Recovery status: present
- FreeLLMAPI dashboard: present
- Donor runtime state: present
- Runner evidence for this checkpoint: not materialized yet

### Inventory Conclusion

All major station components needed for recovery-layer planning were identified. The only material gap for later phases is the authenticated Bridge read path and the absence of task-specific Runner evidence for this checkpoint.
