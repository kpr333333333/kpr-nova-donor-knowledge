# Phase 7 Recovery Layer v1

This directory is a read-only recovery-layer draft for `kpr-nova-donor-knowledge`.

Checkpoint 2 scope:
- document the observed station inventory
- define a safe recovery structure
- mark all unresolved paths, versions, and repositories as `unknown`
- do not change production state
- do not restart production services
- do not add Nova Instructions changes

Evidence used:
- `station_recovery/reports/phase7_station_inventory.md`
- `station_recovery/reports/phase7_component_matrix.yaml`
- `station_recovery/reports/phase7_unknowns_and_conflicts.md`

Observed facts:
- Bridge listener exists on `127.0.0.1:8787`
- unauthenticated Bridge status returns `401 Unauthorized`
- FreeLLMAPI console surface exists and is observable
- an independent KPR Station Console repository was not directly evidenced
- task-specific Runner evidence for this checkpoint is not yet materialized

Safety rules:
- read-only only
- no secrets
- no credential rotation
- no Battle restoration
- no provider reconfiguration
- no direct main push
- no merge

Stop state for this checkpoint:
- `READY_FOR_RECOVERY_DRILL_APPROVAL`
