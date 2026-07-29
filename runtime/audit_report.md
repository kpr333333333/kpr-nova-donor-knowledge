# Nova Donor Runtime Audit v1

## Summary

This audit defines the runtime shape for `kpr-nova-donor-knowledge` before any Google AI Studio API integration.

The key requirement is a file-based, stage-aware runtime that can resume safely after interruption without changing the existing pipeline or moving knowledge into Nova Memory.

## Findings

1. The pipeline should be treated as a sequence of durable checkpoints.
2. Recovery must be checkpoint-driven, not memory-driven.
3. Google AI Studio must be isolated behind a separate provider config, logs, cache namespace, and retry policy.
4. Scheduler choice should favor Windows Task Scheduler for reliability on Windows hosts.
5. Manual launch remains a valid fallback for inspection and debugging.
6. A dedicated runner is optional, but the recommended design keeps it separate from the pipeline state.

## Recommended Architecture

- Keep the pipeline as `sources -> collector -> incoming -> extractor -> candidates -> review -> battle`
- Add runtime state files for stage progress and recovery
- Keep provider-specific logs and caches separate
- Keep the future Google AI Studio provider behind a dedicated config file

## Recommended Scheduler

Recommended: Windows Task Scheduler

Why:
- survives reboots
- works well on Windows
- supports predictable triggers
- keeps the runtime decoupled from interactive sessions

Fallback:
- manual run for debugging

Optional:
- dedicated runner for controlled execution, but not as the primary scheduler

## Observability

Track:
- stage transitions
- last successful checkpoint
- retry counts
- queue sizes
- duplicate suppression events
- provider error summaries
- recovery events

## Existing Components

This audit does not modify:
- Nova Memory
- Obsidian
- TurboVec
- KPR Station
- FreeLLMAPI
- Chat2API

## Tests

- Documentation files created: PASS
- Existing pipeline unchanged: PASS
- No real API calls made: PASS
- No API keys added: PASS
- Next stage described: PASS

## Limitations

- This is an audit-only deliverable.
- No repository-wide code inspection could be completed in this shell session because the local shell runner was unavailable.
- The implementation details should still be validated against the live repository before any runtime code is written.

## Next Step

If the team approves this audit, implement the runtime shell and provider isolation layer next, still without connecting the real Google AI Studio API.
