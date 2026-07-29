# Collector v1

This folder contains the first automatic collector for the Nova donor knowledge repository.

## Responsibilities

- Read `sources/sources.yaml`
- Check GitHub sources without cloning full repositories
- Detect new commits and changed files
- Persist the last observed state in `state.json`
- Emit metadata for new observations into `incoming/`

## Usage

Run the collector once from the repository root:

```bash
python collector/collector.py
```

Optional arguments:

- `--root`: repository root
- `--sources`: source catalog path
- `--state`: state file path
- `--incoming`: output directory for collected artifacts

## State model

`state.json` stores the last seen commit for each source so the collector can resume after a restart or shutdown.

## Output model

Each collected update is written as JSON under `incoming/` with:

- source
- commit
- date
- list of changes
