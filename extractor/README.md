# Extractor v1

The extractor turns Collector output from `incoming/` into structured candidate knowledge cards.

## Responsibilities

- Read Collector artifacts from `incoming/`
- Validate the incoming metadata and change list
- Render candidate knowledge cards into `candidates/YYYY-MM-DD/.../knowledge_card.md`
- Persist processing state in `extractor/state.json`
- Resume safely after shutdown without creating duplicates

## Usage

```bash
python extractor/extractor.py
```

Optional arguments:

- `--config`: extractor config file
- `--root`: repository root
- `--incoming`: override incoming directory
- `--candidates`: override candidates directory
- `--state`: override state file path

## Recovery model

The extractor writes state updates as it processes incoming artifacts so interrupted runs can resume from the saved state.

## Safety rules

- No Nova Memory writes
- No Obsidian sync
- No TurboVec indexing
- No Battle execution
- No external repository cloning
