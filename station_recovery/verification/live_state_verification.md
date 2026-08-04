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

Final verdict rule:
- a final verdict must be based on current live evidence, not documentation or a sandbox drill
- sandbox drill evidence is evidence of the drill only and does not imply production readiness
