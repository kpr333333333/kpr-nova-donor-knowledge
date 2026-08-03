# Phase 7 Checkpoint 3 Sandbox Drill Report

task_id: `kpr-nova-donor-phase7-station-recovery-v1`
run_id: `not_materialized`
status: `READY_FOR_PHASE7_DRAFT_PR_APPROVAL`
repository: `kpr-nova-donor-knowledge`
origin_main_commit: `3d1abe387dec96fa13a1c10afb96de621f263b76`
workspace: `fresh isolated worktree on current origin/main`

## Inventory

components_found:
- Bridge listener
- public station mirror
- FreeLLMAPI console surface
- donor runtime repository
- recovery-layer documentation tree

critical_unknowns:
- authenticated Bridge health
- independent Station Console repository
- task-specific Runner report for this checkpoint
- active memory pointer topology
- live Battle restoration state

console:
- observed: FreeLLMAPI dashboard and desktop surface only
- independent station console: unknown / evidence-needed

## Changed Files

- `station_recovery/reports/phase7_checkpoint3_sandbox_drill_report.md`

## File Hashes

file_hashes_before:
- `station_recovery/README_FIRST.md`: unchanged from checkpoint 2
- `station_recovery/manifest.yaml`: unchanged from checkpoint 2
- `station_recovery/STARTUP_INDEX.yaml`: unchanged from checkpoint 2
- `station_recovery/architecture/component_map.yaml`: unchanged from checkpoint 2
- `station_recovery/verification/component_health_matrix.yaml`: unchanged from checkpoint 2
- `station_recovery/reports/phase7_checkpoint3_sandbox_drill_report.md`: not applicable; new file

file_hashes_after:
- `station_recovery/README_FIRST.md`: `SHA256=11625C11454A96115D15F52D220118A4280B45C3B3BD6EF34239C2F62874DE9E`
- `station_recovery/manifest.yaml`: `SHA256=906720E5B0C2941DC7053EA1EE005E7C9D8EB8D7B8F10D6BCCCFC39B3CDE31FC`
- `station_recovery/architecture/station_overview.md`: `SHA256=2DAA1F3065F0F84E8E2A6D166A648A6B5977E62D1458EC8FA2A05768AFFA001B`
- `station_recovery/configuration_examples/console.example.yaml`: `SHA256=CAC73BB5F1E10419A1183EA380C6858FB5A3C15554EEC86F893D7C400BDD5D49`
- `station_recovery/reports/phase7_checkpoint3_sandbox_drill_report.md`: self-hash captured externally after final write; not embedded to avoid stale self-reference

## Schemas

- YAML parse: pass
- JSON parse: pass
- relative link scan: pass
- secret scan: pass
- path scan: pass

## Startup Bootstrap

startup_orientation:
- read `README_FIRST.md`
- read `manifest.yaml`
- compared the inventory reports
- confirmed the observed bridge/console/runtime surfaces

live_verification:
- `git rev-parse origin/main`
- `git rev-parse HEAD`
- `git status --short`
- `Get-NetTCPConnection -LocalPort 8787`
- `Get-CimInstance Win32_Process -Filter "ProcessId=8652"`
- `Invoke-WebRequest http://127.0.0.1:8787/v1/status`
- `Get-Content` for `LAST_RUN.md`
- `Get-Content` for `KPR_BRIDGE_STATUS.md`
- `Get-Content` for `KPR_CONTROLLER_CARD.json`
- `Get-Content` for `KPR_LIVE_EXECUTION_STATUS.json`
- `Get-Content` for `KPR_AGENT_STATUS.json`
- `Get-Content` for `KPR_TASK_QUEUE_STATUS.md`

## Drills

drill_id: `phase7-checkpoint3-sandbox-01`
scenario: `startup orientation and live verification`
preconditions:
- fresh isolated worktree on current `origin/main`
- checkpoint 2 recovery layer present
- no production restart or config change
commands:
- `git rev-parse origin/main`
- `git rev-parse HEAD`
- `git status --short`
- `Get-NetTCPConnection -LocalPort 8787 -ErrorAction SilentlyContinue | Select-Object LocalAddress,LocalPort,OwningProcess,State`
- `Get-CimInstance Win32_Process -Filter "ProcessId=8652" | Select-Object ProcessId,ExecutablePath,CommandLine,CreationDate`
- `Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8787/v1/status`
- `Get-Content` for current public status surfaces
exit_codes:
- `git rev-parse origin/main`: `0`
- `git rev-parse HEAD`: `0`
- `git status --short`: `0`
- listener query: `0`
- process query: `0`
- unauthenticated status probe: `0` with HTTP `401`
- public status reads: `0`
artifacts:
- `station_recovery/README_FIRST.md`
- `station_recovery/manifest.yaml`
- `station_recovery/STARTUP_INDEX.yaml`
- `station_recovery/architecture/*`
- `station_recovery/bootstrap/*`
- `station_recovery/installation/*`
- `station_recovery/configuration_examples/*`
- `station_recovery/checkpoints/*`
- `station_recovery/recovery_playbooks/*`
- `station_recovery/failure_patterns/*`
- `station_recovery/verification/*`
- `station_recovery/rollback/*`
- `station_recovery/versions/*`
- `station_recovery/schemas/*`
- `station_recovery/reports/phase7_checkpoint3_sandbox_drill_report.md`
observed:
- Bridge listener present on `127.0.0.1:8787`
- Bridge PID `8652`
- Bridge command line points to `start_bridge_explicit.py`
- unauthenticated Bridge status returned `401 Unauthorized`
- controller/live/agent surfaces remain cleared to `none` / `idle`
- queue surface still reflects the older phase2 task and not this checkpoint
expected:
- stale checkpoint must not produce PASS
- authenticated Bridge health remains unverified
- independent Station Console remains unknown
- rollback can be reasoned about without production mutation
negative_checks:
- no invented authenticated Bridge health
- no invented Runner run_id
- no invented KPR Station Console repository
- no production restart
- no config change
- no memory or Battle restoration
rollback:
- pass
- no live state was mutated, so rollback is a no-op confirmation only
branch:
- `unknown` until the draft PR checkpoint
pull_request:
  number: `unknown`
  url: `unknown`
  draft: `false`
  base: `unknown`
  head: `unknown`
ci_checks:
- `not_run`
battle_status:
- `WARN — BATTLE_PENDING`
limitations:
- authenticated Bridge health not directly verified
- independent Station Console not identified
- task-specific Runner evidence still missing
- no draft PR created in this checkpoint
next_step:
- request approval for checkpoint 4 draft PR creation
verdict: `READY_FOR_PHASE7_DRAFT_PR_APPROVAL`
