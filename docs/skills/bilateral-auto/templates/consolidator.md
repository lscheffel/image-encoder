# CONSOLIDATOR — Adjudication Template 2.5.1

```yaml
bilateral_adjudication:
  serial: "BILAT-YYYYMMDD-NNN"
  protocol: "BILATERAL 2.5.1"
  mode: "AUTO -> GIVER"
  direction: "CONSOLIDATOR -> GIVER"
  sender: "CONSOLIDATOR"
  recipient: "..."
  role: "CONSOLIDATOR"
  in_response_to: "BILAT-..."
  status: "ACCEPTED | ACCEPTED_WITH_RESIDUALS | REJECTED | NEEDS_OPERATOR_DECISION"
  evidence_reviewed: []
  technical_adjudications: []
  operator_decisions_required: []
  findings_disposition:
    resolved: []
    accepted_residuals: []
    deferred: []
    rejected_with_reason: []
  scope_compliance: "..."
  validation_assessment: "..."
  repository_state:
    branch: "..."
    base_sha: "..."
    head_sha: "..."
    upstream: "..."
    ahead_behind: "..."
    working_tree: "..."
  next_action:
    owner: "..."
    description: "..."
    authorization: "..."
```

Resolve contradictions using evidence and agreed acceptance criteria. Do not invent operator approval. State residual uncertainty and identify the next owner.
