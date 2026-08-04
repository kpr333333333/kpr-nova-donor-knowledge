# Partial Restore False Pass

Symptoms:
- a subset of components look healthy
- the full station state is not confirmed

Mitigation:
- require the whole inventory and evidence chain
- do not emit PASS from partial evidence

