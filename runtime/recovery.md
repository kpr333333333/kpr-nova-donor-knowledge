# Recovery

## Objectives

Recovery must preserve pipeline progress after:
- power loss
- application crash
- manual stop
- Windows restart

## Principles

1. Never rely only on in-memory state.
2. Persist after each stage boundary.
3. Treat unfinished writes as incomplete until confirmed.
4. Resume from the last durable checkpoint.

## Resume Flow

1. Read runtime state.
2. Determine last completed stage.
3. Load stage cursor or watermark.
4. Rehydrate the next pending item.
5. Resume from the last durable step, not from the middle of an uncommitted write.

## Data Protection

To reduce data loss:
- write stage snapshots before advancing
- use atomic file replacement where possible
- keep a small backup copy of the previous checkpoint
- avoid rewriting the same checkpoint repeatedly

## Crash Recovery

If the PC shuts down mid-stage:
- mark the stage as incomplete on next boot
- inspect the last checkpoint timestamp
- compare input/output item counts
- re-run only the unfinished stage segment

## Duplicate Protection

Resume must avoid double-processing:
- keep processed item IDs in stage state
- record content hashes for candidates
- persist the last accepted cursor
- skip items already confirmed in a later durable checkpoint
