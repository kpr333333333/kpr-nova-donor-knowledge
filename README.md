# Nova Donor Knowledge

This repository is a public donor knowledge library for Nova.

It is not Nova main memory, and it must stay separate from:

- Nova memory
- Obsidian sync content
- TurboVec indexes
- KPR Station runtime data

## Publication model

The repository is read-heavy and PR-only for writes:

```text
Sources
→ Collector
→ Gemini
→ Review
→ Battle when required
→ Pull Request
→ GitHub
→ Nova reads
```

## Published links

- Source catalog: [metadata/sources.yaml](metadata/sources.yaml)
- Donor index: [metadata/NOVA_DONOR_INDEX.json](metadata/NOVA_DONOR_INDEX.json)
- First approved artifact: [review/approved/2026-07-31/donor-2026-07-31-prompt-engineering-guide-57673726396d/knowledge_card.md](review/approved/2026-07-31/donor-2026-07-31-prompt-engineering-guide-57673726396d/knowledge_card.md)
- First run report: [reports/kpr_nova_donor_bounded_e2e_pipeline_v1_report.md](reports/kpr_nova_donor_bounded_e2e_pipeline_v1_report.md)
- Battle report: [battle/reports/2026-07-31/donor-2026-07-31-prompt-engineering-guide-57673726396d/battle_report.md](battle/reports/2026-07-31/donor-2026-07-31-prompt-engineering-guide-57673726396d/battle_report.md)

## Safety

Do not store secrets, private station configuration, or Nova main-memory content here.
This repository is for curated external donor knowledge only.
