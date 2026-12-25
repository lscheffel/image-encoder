# CONSOLIDATOR — Adjudication Template (`4.0.1`)

> Operational projection of `references/output-contract.md` (SSOT). Do not redefine schemas here.

```yaml
bilateral_adjudication:
  stream_id: "<lowercase-slug>"           # preserved from stream
  serial: "BILAT-YYYYMMDD-NNN"            # monotonic NNN within stream_id
  protocol: "BILATERAL 4.0.1"
  profile: "LIGHT | STANDARD | CRITICAL"
  mode: "AUTO | EXPLICIT"
  role: "CONSOLIDATOR"
  direction: "CONSOLIDATOR -> GIVER"      # or CONSOLIDATOR -> OPERATOR / NONE on closure
  sender: "<AGENT_ID>"
  recipient: "<AGENT_ID>"
  in_response_to: "BILAT-YYYYMMDD-NNN"
  status: "ACCEPTED | ACCEPTED_WITH_RESIDUALS | REJECTED | NEEDS_OPERATOR_DECISION"
  writer_ownership:
    current_writer: "<AGENT_ID | NONE>"
    transfer_requested: true | false
    previous_writer_stopped: true | false | "NOT_APPLICABLE"
  repository:
    name: "owner/repository"
    branch: "<branch-name>"
    base_sha: "<40-hex>"                  # UNKNOWN forbidden when closing STANDARD/CRITICAL
    head_sha: "<40-hex>"                  # UNKNOWN forbidden when closing STANDARD/CRITICAL
    head_changed: false
    head_change_reason: null
    upstream: "<remote/branch | UPSTREAM_NOT_CONFIGURED>"
    ahead_behind: "<ahead>/<behind> | NOT_CHECKED"
    worktree_state:
      status: "CLEAN | DIRTY | NOT_CHECKED"
      staged: []
      unstaged: []
      untracked: []
      preexisting_wip_preserved: true | false | "NOT_APPLICABLE"
  authorization:
    status: "OPERATOR_AUTHORIZED | NOT_AUTHORIZED | NOT_REQUIRED"
    required_for_next_action: true | false
    operator_declaration_ref: "<exact operator message/quote | null>"  # never self-authored
    authorized_operations: []
    gated_operations: []
    scope: []
    prohibited: []
  evidence_reviewed: []
  scope_compliance: "<assessment>"
  validation_assessment: "<assessment>"
  operator_decisions_required: []
  findings: []                            # typed list; OPEN items never compacted out
  rulings:                                # typed list; see output-contract.md §5
    - id: "DEC-NNN"
      authority: "OPERATOR_AUTHORIZED | TECHNICAL_ADJUDICATION | PROPOSAL | RECOMMENDATION"
      subject: "<decision topic>"
      decision: "APPROVED | CONDITIONALLY_APPROVED | REJECTED | DEFERRED | NEEDS_OPERATOR"
      rationale: "<evidence-based rationale>"
      linked_findings: []
  ledger:                                 # optional in LIGHT; mandatory in STANDARD/CRITICAL
    entries_count: 0
    compacted_segments: []                # canonical format: json-utf8-sortkeys-compact-v1 (SHA-256)
    entries: []
  next_action:
    owner: "GIVER | OPERATOR | NONE"
    description: "<follow-up handoff, operator decision, or cycle closed>"
  end:                                    # MUST be the final direct key of the envelope
    status: "IN_PROGRESS | AWAITING_OPERATOR | RECOVERY_REQUIRED | CLOSED"
    complete: true                        # CLOSED only when criteria met & BLOCKER/MATERIAL dispositioned
```

**Notes:**
- `CLOSED` is **exclusively** emitted by `CONSOLIDATOR` once acceptance criteria are met and every `BLOCKER`/`MATERIAL` finding is dispositioned (`RESOLVED`, `ACCEPTED_RESIDUAL`, or `REJECTED` with evidence).
- Close from existing evidence without repeating investigation, execution, or audit. One consolidated corrective round is standard; require absence of known critical/material defects in scope, not abstract perfection.
- `CONSOLIDATOR` cannot promote its own ruling or model judgment into `OPERATOR_AUTHORIZED`.
- Stream divergence, lost serial, or ambiguous sequence MUST halt with `end.status: AWAITING_OPERATOR`, never `RECOVERY_REQUIRED`.
