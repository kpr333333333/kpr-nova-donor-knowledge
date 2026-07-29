# Nova Donor Runtime Audit v1

This directory documents the proposed runtime layer for `kpr-nova-donor-knowledge` before any Google AI Studio API integration.

Scope:
- runtime lifecycle
- recovery and restart behavior
- scheduler options
- provider isolation for future Google AI Studio API use
- limits, safety, and observability

Out of scope:
- real API keys
- real model requests
- changes to Nova Memory
- changes to Obsidian
- changes to TurboVec
- changes to KPR Station
- changes to FreeLLMAPI
- changes to Chat2API

Current pipeline shape:
- sources
- collector
- incoming
- extractor
- candidates
- review
- battle

Recommended runtime contract:
- keep runtime state file-based and auditable
- keep provider-specific runtime state isolated
- keep future Google AI Studio traffic behind its own provider config and logs
- keep resume/recovery deterministic after power loss or interruption

Primary deliverables:
- `architecture.md`
- `config.example.yaml`
- `recovery.md`
- `limits.md`
- `audit_report.md`
