# Stale Last Run

Symptoms:
- LAST_RUN points to an unrelated or older task
- current checkpoint lacks a dedicated runner artifact

Mitigation:
- keep LAST_RUN as evidence only
- do not treat it as current checkpoint PASS

