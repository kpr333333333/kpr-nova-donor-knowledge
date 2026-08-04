# Dependency Graph

```mermaid
flowchart TD
  A["README_FIRST"] --> B["Manifest"]
  B --> C["Station overview"]
  B --> D["Current state template"]
  B --> E["Startup index"]
  E --> F["Verification"]
  F --> G["Recovery drill approval"]
  G --> H["Build phase"]
```

Observed operational dependencies:
- Bridge depends on the local Python runtime and its explicit start command.
- Public status mirror depends on the station vault mirror.
- Recovery planning depends on the three checkpoint-1 inventory reports.
- Recovery drill approval depends on authenticated Bridge evidence and task-specific Runner evidence.

