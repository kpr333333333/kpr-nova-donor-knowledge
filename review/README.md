# Review Gate v1

Review Gate receives candidate knowledge cards from the extractor and turns them into a controlled review queue.

## Responsibilities

- Read candidate cards from `candidates/`
- Stage them in `review/pending/`
- Promote items to `review/approved/` or `review/rejected/`
- Persist processing state in `review/state.json`
- Materialize the review ledger in `review/manifest.yaml`

## Status model

- `candidate` becomes `pending` in the review queue
- `approved` becomes `accepted`
- `rejected` becomes `declined`

## Recovery model

The gate keeps state on disk so it can resume after shutdown without duplicating queue entries.

## Safety rules

- No Nova Memory writes
- No Obsidian sync
- No TurboVec indexing
- No Battle execution
- No automatic promotion outside this repository
