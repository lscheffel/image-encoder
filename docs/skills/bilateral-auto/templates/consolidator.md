---
bilateral:
  protocol: BILATERAL
  version: "2.4.0"
  schema: "2.0"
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
  open_items: []
---
# CONSOLIDATOR — Decision and Artifact Consolidation
## Basis
Identify source handoffs/returns, actual state, and limitations.
## Decision register
For each item: ID, status (approved-by-operator/proposed/conditional/superseded/rejected), decision, rationale, trade-offs, evidence, validation. Never infer operator approval.
## Domain artifact
Produce the requested ADR, specification, plan, backlog, protocol, or equivalent; keep it self-contained and evidence-consistent.
## Traceability
Map material decisions and requirements to evidence/source rounds.
## Open issues and risks
Separate blockers, validations, operator decisions, and optional improvements.
## Execution boundary
State whether documentation-only, implementation, or other authorized scope. Consolidation does not authorize implementation/publication.
**Close:** deliver artifact and identify next authorized step.
