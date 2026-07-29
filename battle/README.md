# Nova Donor Knowledge Battle Gate v1

`battle/` is a quality gate for approved donor knowledge candidates inside
`kpr-nova-donor-knowledge`.

Purpose:

- read approved cards from `review/approved/`
- create a local battle queue
- evaluate each candidate with a pluggable adapter
- store battle records, reports, and recovery state
- keep the donor repository separate from Nova Memory, Obsidian, TurboVec,
  and KPR Station runtime data

Current adapter mode:

- `mock` for local verification
- future adapters can be added under `battle/adapters/`

Usage:

```powershell
python battle\battle.py --action sync
```

Outputs:

- `battle/state.json`
- `battle/manifest.yaml`
- `battle/queue/`
- `battle/reports/`
