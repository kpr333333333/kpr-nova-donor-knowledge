# Clean Machine Bootstrap

This file describes the intended recovery posture, not an execution recipe for the live station.

Bootstrap sequence:
1. verify clean worktree
2. open the startup index
3. confirm the live Bridge listener
4. compare expected surfaces with current inventory
5. record mismatches
6. stop before any production action

If a machine is rebuilt later, the recovery layer must be treated as documentation support only.

