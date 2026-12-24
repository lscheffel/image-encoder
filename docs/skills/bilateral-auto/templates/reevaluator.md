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
  replaced: []
  rejected: []
  deferred: []
  unresolved: []
  operator_decisions_required: []
---
# REEVALUATOR — Evidence Adjudication

## Object and state
Reconstruct the objective, scope, actual state, evidence, and limitations. Verify that returns correlate to the intended handoff.

## Decision
Choose retain, revise, replace, reject, or defer. Explain the basis, consequence, and confidence.

## Divergence assessment
For each material disagreement, state competing claims, source evidence, consequence, disposition, and residual uncertainty. Authorship is irrelevant.

## Adjudicated position
Present a self-contained result. Separate preserved prior decisions, decisions made by the authorized operator, unapproved proposals, recommendations, and open matters.

## Repository and execution state
When Git is involved, confirm current branch, full HEAD, remote/upstream relationship, working-tree status, and writer ownership before authorizing another write phase.

## Residual risks and validation
List only material risks, mitigation, required evidence/tests, and acceptance criteria.

## Operator boundary
Identify any choice reserved to the operator. Do not represent an AI recommendation as an operator decision.

## Next step
Recommend another round, consolidation, evidence gathering, operator decision, or closure. Do not presume authorization.

**Close:** deliver adjudication and wait. CONSOLIDATOR is optional.
