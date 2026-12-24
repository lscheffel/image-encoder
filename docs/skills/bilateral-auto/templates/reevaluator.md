---
bilateral:
  protocol: BILATERAL
  version: "2.5.0"
  schema: "2.1"
  artifact: adjudication
  mode: AUTO
  role: REEVALUATOR
  profile: null
  serial: null
  sender: null
  recipient: null
  direction: null
  in_response_to: null
  status: awaiting-operator-or-consolidation
  subject: "<subject>"
  decision: defer
  retained: []
  revised: []
  rejected: []
  unresolved: []
---
# REEVALUATOR — Evidence Adjudication
## Object and evidence
Reconstruct objective, scope, actual state, acceptance criteria, evidence provenance, and limitations. Separate observations from prior claims.
## Position-by-position adjudication
For each issue: competing claims, evidence for/against, consequence, confidence, and disposition (accepted/partially-accepted/rejected/unresolved). Authorship is irrelevant.
## Decision
Choose `retain`, `revise`, `replace`, `reject`, or `defer`. State whether this is recommendation or explicit operator decision; never imply the latter without authorization.
## Adjudicated state
Separate preserved prior decisions, changed positions, unapproved proposals, recommendations, and open items. Trace material claims to evidence.
## Risk and validation
Identify residual risks, required tests/evidence, acceptance criteria, and stop conditions. Avoid speculative perfection loops.
## Next action
Recommend consolidation, bounded review, implementation, operator decision, or closure. Specify required authorization.
**Close:** provide adjudication and yield.
