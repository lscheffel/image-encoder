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
  open_items: []
---
# CONSOLIDATOR — Decision and Artifact Consolidation
## Sources and state
Identify handoffs, returns, decisions, artifacts, exact versions/refs, evidence inspected, limitations, and repository state.
## Decision register
For each item record ID, status (operator-approved/proposed/conditional/superseded/rejected), decision, authority/date, rationale, trade-offs, evidence, and validation. Never infer approval.
## Durable artifact
Produce the requested ADR, specification, plan, backlog, code/documentation change, or equivalent. Keep it self-contained, consistent, traceable, and scoped.
## Engineering and Git record
Report changed paths/hashes, tests/outcomes, branch/base/HEAD/upstream, worktree state, and commit/push/merge status. Documentation-only is not implementation.
## Open issues and risks
Separate blockers, required validation, operator decisions, and optional improvements. Preserve unresolved disagreement.
## Execution boundary
State exactly what was authorized and performed. Consolidation does not authorize commit, push, merge, release, or deployment.
**Close:** deliver artifact and identify next authorized step.
