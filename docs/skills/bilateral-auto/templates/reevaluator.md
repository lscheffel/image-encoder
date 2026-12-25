# REEVALUATOR — Independent Audit Template (`4.0.1`)

> Operational projection of `references/output-contract.md` (SSOT). Do not redefine schemas here.

```yaml
bilateral_audit:
  stream_id: "<lowercase-slug>"           # preserved from stream
  serial: "BILAT-YYYYMMDD-NNN"            # monotonic NNN within stream_id
  protocol: "BILATERAL 4.0.1"
  profile: "LIGHT | STANDARD | CRITICAL"
  mode: "AUTO | EXPLICIT"
  role: "REEVALUATOR"
  direction: "REEVALUATOR -> CONSOLIDATOR"
  sender: "<AGENT_ID>"
  recipient: "<AGENT_ID>"
  in_response_to: "BILAT-YYYYMMDD-NNN"
  status: "AUDIT_COMPLETE | AUDIT_BLOCKED"
  writer_ownership:
    current_writer: "NONE"                # REEVALUATOR is strictly read-only
    transfer_requested: false
    previous_writer_stopped: true
  repository:
    name: "owner/repository"
    branch: "<branch-name>"
    base_sha: "<40-hex>"
    head_sha: "<40-hex>"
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
  target:                                 # mandatory in STANDARD/CRITICAL; UNKNOWN SHAs forbidden on AUDIT_COMPLETE
    repository: "owner/repository"
    branch: "<branch-name>"
    base_sha: "<40-hex>"
    head_sha: "<40-hex>"
    diff_scope: []
    worktree_state:
      status: "CLEAN | DIRTY | NOT_CHECKED"
      staged: []
      unstaged: []
      untracked: []
      preexisting_wip_preserved: true | false | "NOT_APPLICABLE"
    blind_first_pass:
      required: true | false              # mandatory true in CRITICAL
      stage: "INITIAL_BLIND | POST_DISCLOSURE | NOT_APPLICABLE"
      rationale_withheld_until_verdict: true | false
  independence:
    read_only: true
    files_modified: false
  authorization:
    status: "NOT_REQUIRED | OPERATOR_AUTHORIZED"
    required_for_next_action: false
    operator_declaration_ref: null
    authorized_operations: ["read_only_audit"]
    gated_operations: []
    scope: []
    prohibited: ["edit_files", "stage", "commit", "push"]
  criteria: []
  verified_requirements: []
  unverified_requirements: []
  overall_assessment: "<evidence-based summary>"
  findings:                               # typed list; empty [] allowed
    - id: "AUD-NNN"                       # immutable; never reused across distinct defects
      linked_from: null                   # set to prior AUD-NNN on material claim change
      severity: "BLOCKER | MATERIAL | MINOR | NIT"
      classification: "CONFIRMED_DEFECT | MATERIAL_RISK | MISSING_EVIDENCE | IMPROVEMENT | STYLE"
      claim: "<verifiable technical claim>"
      evidence: "<exact path/line/command/output>"
      impact: "<concrete impact>"
      status: "OPEN | RESOLVED | ACCEPTED_RESIDUAL | DEFERRED | REJECTED"
      authored_by: "<AGENT_ID>"
      implemented_by: "<AGENT_ID | null>"
      verified_by: "<AGENT_ID | null>"    # distinct from implemented_by for BLOCKER/MATERIAL in CRITICAL
  rulings: []
  ledger:                                 # optional in LIGHT; mandatory in STANDARD/CRITICAL
    entries_count: 0
    compacted_segments: []
    entries: []
  next_action:
    owner: "CONSOLIDATOR"
    description: "<adjudicate findings and target>"
  end:                                    # MUST be the final direct key of the envelope
    status: "IN_PROGRESS | AWAITING_OPERATOR | RECOVERY_REQUIRED"  # CLOSED is exclusive to CONSOLIDATOR
    complete: true                        # envelope completion only, never cycle closure
```

**Notes:**
- Seal `INITIAL_BLIND` verdict **before** receiving executor prose justification or self-assessment.
- Keep findings proportional to risk and scope. Do not turn known, documented limitations into corrective rounds without demonstrated materiality.
- Any revision after seeing executor rationale requires a new serial with `stage: "POST_DISCLOSURE"` and explicit ledger events (`finding_reclassified` / `finding_status_changed` / `finding_linked`) preserving the original record.
- Never silently mutate a finding's `claim` or `severity`.
