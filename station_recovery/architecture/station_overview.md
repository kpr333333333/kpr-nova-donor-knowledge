# Station Overview

The observed station is a multi-surface KPR environment with a live Bridge, public status mirror, donor runtime repository, and a FreeLLMAPI console surface.

Observed and confirmed:
- Bridge listener on `127.0.0.1:8787`
- unauthenticated Bridge read returns `401 Unauthorized`
- public status mirror exists under the station vault `Public_Status/`
- donor repository exists as `kpr-nova-donor-knowledge`
- clean isolated worktree for this phase exists as the fresh origin/main baseline worktree
- FreeLLMAPI dashboard/desktop surface exists as `freellmapi`

Unknown or evidence-needed:
- separate KPR Station Console repository
- authenticated Bridge read path
- task-specific Runner evidence for this checkpoint
- exact KPR Console launch topology beyond FreeLLMAPI
