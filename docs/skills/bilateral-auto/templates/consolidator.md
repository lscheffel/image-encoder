---
bilateral:
  protocol: BILATERAL
  version: "2.5.0"
  schema: "2.1"
  artifact: consolidation
  mode: AUTO
  role: CONSOLIDATOR
  profile: null
  serial: null
  sender: null
  recipient: null
  direction: null
  in_response_to: null
  status: proposed-for-operator-review
  subject: "<subject>"
  decision_status: proposed
  approved_decisions: []
  conditional_decisions: []
  proposals: []
  open_items: []
---
# CONSOLIDATOR — Decision and Artifact Consolidation

## Basis
Identify source handoffs and returns, actual state, approval authority, and evidence limitations.

## Decision register
For each item, record ID, status (approved-by-operator, conditional, proposed, superseded, or rejected), decision, approving authority/date where known, rationale, trade-offs, evidence, and validation.

## Domain artifact
Produce the requested ADR, specification, plan, backlog, protocol, or equivalent. Keep it self-contained and consistent with approved decisions. Label proposals as proposals.

## Traceability
Map material requirements and decisions to the source exchange, evidence, artifacts, and validation.

## Git and publication boundary
State whether the result is documentation-only, local-only, committed, pushed, merged, released, or deployed. These states are distinct. Consolidation does not itself authorize a commit, push, merge, release, or deployment.

## Open issues and risks
Separate blockers, operator decisions, required validation, accepted risks, and optional improvements.

**Close:** deliver the consolidated artifact and identify the next authorized step.
