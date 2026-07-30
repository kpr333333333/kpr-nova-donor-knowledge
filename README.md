# NOVA DONOR KNOWLEDGE

NOVA DONOR KNOWLEDGE is an external knowledge library for Nova that grows separately from Nova's main memory.

It is a donor and research repository, not the operational Nova memory layer.

## Purpose

This repository collects external AI and LLM research, architecture notes, coding practices, security knowledge, and Battle review findings that can inform Nova without becoming part of the core memory system.

## Architecture

```text
External Sources
↓
Donor Repository
↓
Analysis
↓
Battle Review
↓
Nova Usage
```

## What belongs here

- curated research sources
- architectural patterns
- engineering practices
- security references
- analysis notes and Battle outcomes

## What does not belong here

- Nova primary memory
- Obsidian memory sync content
- TurboVec indexes
- KPR Station runtime data

## Current repository structure

- `sources/sources.yaml`
- `sources/filter_policy.yaml`
- `metadata/changelog.md`
- `metadata/versions.yaml`

## Working rules

- keep the repository external to Nova memory
- prefer curated references over bulk mirroring
- record changes through metadata and version history
- review findings before promoting anything to Nova usage
