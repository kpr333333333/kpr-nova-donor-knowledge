# Bridge Recovery Playbook

Observed baseline:
- Bridge listener present on `127.0.0.1:8787`
- unauthenticated read returns `401 Unauthorized`
- authenticated read path remains evidence-needed

Recovery intent:
1. verify current listener
2. verify current auth boundary
3. avoid restart unless later checkpoint explicitly approves it
4. record mismatch state only

