# Runner Recovery Playbook

Observed baseline:
- task-specific Runner evidence is not materialized for checkpoint 2
- existing LAST_RUN evidence belongs to a different task

Recovery intent:
1. identify the future materialized run
2. map task_id to run_id
3. compare report path and queue evidence
4. do not invent a run identifier

