---
bilateral:
  protocol: BILATERAL
  version: "2.4.0"
  schema: "2.0"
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
# REEVALUATOR — Adjudication
## Object and state
Reconstruct objective, scope, state, evidence, and limitations.
## Decision
`retain` | `revise` | `replace` | `reject` | `defer`; explain basis and confidence.
## Divergence assessment
For each disagreement: competing claims, evidence, consequence, disposition (accepted/partially-accepted/rejected/unresolved). Authorship is irrelevant.
## Adjudicated position
Present a self-contained result. Separate preserved prior decisions, changed decisions, unapproved proposals, recommendations, and open matters.
## Residual risks and validation
List risks, mitigation, required evidence/tests, and acceptance criteria.
## Next step
Recommend another round, consolidation, evidence gathering, operator decision, or closure. Do not presume authorization.
**Close:** deliver and wait. CONSOLIDATOR is optional.
