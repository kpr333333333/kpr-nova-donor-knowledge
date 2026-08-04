# Rollback Policy

Checkpoint 2 is documentation only.

Rollback rules for later phases:
- do not mutate production state during this checkpoint
- if a later drill changes anything, restore the last verified state first
- preserve evidence and generated manifests

