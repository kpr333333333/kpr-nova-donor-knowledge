# Live State Verification

Observed live facts:
- Bridge listener: present
- unauthenticated Bridge status: `401 Unauthorized`
- FreeLLMAPI console surface: present
- independent Station Console repo: unknown
- Runner checkpoint evidence: missing

Verification rule:
- the recovery layer may only reflect directly observed state
- any unobserved path, version, or repository must remain `unknown`

