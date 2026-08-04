# Console Recovery Playbook

Observed baseline:
- FreeLLMAPI dashboard and desktop surface exist
- independent KPR Station Console repository is not directly evidenced

Trust boundary:
- Console is an operator display and untrusted observation surface
- Console is not execution truth
- Console is not source of truth
- any consequential console claim must be correlated with live Bridge, Runner, process/listener, log, task/run identity, or provider-response evidence

Recovery intent:
1. treat FreeLLMAPI as the only observed console surface
2. mark separate KPR Console evidence as unknown until found
3. avoid assuming any dashboard rebuild or backend coupling
