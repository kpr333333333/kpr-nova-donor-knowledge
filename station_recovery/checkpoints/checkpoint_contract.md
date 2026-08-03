# Checkpoint Contract

Checkpoint 2 contract:
- use the inventory reports as evidence
- do not invent a separate KPR Console repository
- document only the observed FreeLLMAPI console surface
- mark the independent Station Console as unknown/evidence-needed
- record unauthenticated Bridge 401 as expected security behavior
- do not claim authenticated Bridge health until directly verified
- treat checkpoint evidence as fresh only when it comes from the current checkpoint artifacts; older checkpoint evidence stays stale
- stale checkpoint evidence cannot produce PASS
- retry ceiling: one approval-gated retry per checkpoint before new evidence is required
- stop at `READY_FOR_RECOVERY_DRILL_APPROVAL`

Anything unresolved must be explicitly labeled `unknown` or `evidence-needed`.
