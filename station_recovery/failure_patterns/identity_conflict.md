# Identity Conflict

Symptoms:
- task_id and run_id do not point to the same active attempt
- controller and queue disagree
- live execution points to another task

Mitigation:
- record the mismatch
- do not invent identity
- stop and request reconciliation

