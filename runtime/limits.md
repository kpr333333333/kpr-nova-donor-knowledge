# Limits and Safety

## Rate Limiting

Future Google AI Studio calls should be throttled independently from other providers.

Recommended policy:
- per-provider request budget
- backoff on 429 and quota-related errors
- respect provider reset windows when known
- fail closed rather than silently flooding retries

## Retry Policy

Recommended retry behavior:
- retry only transient failures
- cap attempts at a small number
- use exponential backoff
- persist retry metadata in stage state

## Duplicate Prevention

Prevent repeated work using:
- source identity
- content hash
- stage name
- candidate identity

If a candidate already exists in a later stage, the earlier stage should not recreate it.

## Cache Policy

Use isolated caches:
- provider cache
- stage cache
- analysis cache

Never share the future Google AI Studio cache namespace with other API providers.

## Failure Handling

If the provider is unavailable:
- record the failure
- stop advancing the pipeline
- keep the last successful checkpoint
- surface the error in observability

If review or battle rejects a record:
- keep the rejection trace
- do not overwrite the prior accepted state
- preserve the audit trail
