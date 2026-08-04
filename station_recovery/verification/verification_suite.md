# Verification Suite

This checkpoint uses a document-first verification suite.

Required parse checks:
- Markdown parse
- YAML parse
- JSON parse
- broken-link scan
- unknown-path scan

Required evidence checks:
- inventory reports cited
- Bridge 401 recorded as expected security behavior
- separate station console marked unknown
- freshness check: only current checkpoint evidence may support approval
- freshness check: latest_verified.captured_at and latest_verified.current_observation_time must both be present and parseable
- stale checkpoint check: stale evidence must not be promoted to PASS
- retry ceiling check: do not exceed the approval-gated retry limit
- no secrets recorded
