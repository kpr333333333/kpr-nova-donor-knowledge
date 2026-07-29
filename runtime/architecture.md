# Runtime Architecture

## Goal

Prepare a safe runtime layer for the donor pipeline without connecting real APIs yet.

## Pipeline Lifecycle

The existing pipeline remains conceptually unchanged:

1. `sources`
2. `collector`
3. `incoming`
4. `extractor`
5. `candidates`
6. `review`
7. `battle`

Each stage should be treated as a durable checkpoint boundary.

## Runtime Responsibilities

The runtime layer should:
- load configuration
- initialize directories
- ensure stage state files exist
- execute one stage at a time
- record stage progress
- persist failures with enough context to resume safely

## State Files

Recommended minimal state files:
- `runtime/state/runtime.json`
- `runtime/state/stages/<stage>.json`
- `runtime/logs/runtime.log`
- `runtime/logs/providers/google-ai-studio.log`

Suggested state content:
- current stage
- last successful stage
- current item id
- timestamps
- retry count
- last error summary
- resume cursor or watermark

## Failure Points

The most likely failure points are:
- collector interruption
- extractor interruption
- candidate deduplication failure
- review gate refusal
- battle gate refusal
- machine shutdown during write

Each failure should leave a durable stage record and never partially advance the pipeline without a written checkpoint.

## Isolation Principle

The future Google AI Studio API provider must remain isolated from the rest of the system:
- separate config section
- separate provider implementation
- separate logs
- separate retry and rate-limit policy
- separate cache namespace

That isolation prevents accidental cross-contamination with Nova Memory, Obsidian, TurboVec, KPR Station, FreeLLMAPI, and Chat2API.
