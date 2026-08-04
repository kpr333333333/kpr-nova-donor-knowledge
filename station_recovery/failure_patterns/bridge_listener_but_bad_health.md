# Bridge Listener but Bad Health

Symptoms:
- listener exists
- unauthenticated or unaudited reads fail

Mitigation:
- accept listener presence as partial evidence only
- require direct authenticated health before claiming readiness

