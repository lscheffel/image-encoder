# GIVER — Handoff Template (`4.0.1`)

> Operational projection of `references/output-contract.md` (SSOT). Do not redefine schemas here.

```yaml
bilateral_handoff:
  stream_id: "<lowercase-slug>"           # operator-allocated; 3-64 chars ^[a-z0-9][a-z0-9._-]{2,63}$
  serial: "BILAT-YYYYMMDD-NNN"            # monotonic NNN within stream_id (date is metadata only)
  protocol: "BILATERAL 4.0.1"
  profile: "LIGHT | STANDARD | CRITICAL"
  mode: "AUTO | EXPLICIT"
  role: "GIVER"
  direction: "GIVER -> TAKER"
  sender: "<AGENT_ID>"
  recipient: "<AGENT_ID>"
  in_response_to: "BILAT-YYYYMMDD-NNN | null"   # null ONLY on stream bootstrap
  status: "READY_FOR_TAKE"
  writer_ownership:
    current_writer: "<AGENT_ID | NONE>"
    transfer_requested: true | false
    previous_writer_stopped: true | false | "NOT_APPLICABLE"
  repository:
    name: "owner/repository"
    branch: "<branch-name>"
    base_sha: "<40-hex | UNKNOWN>"        # UNKNOWN only in bootstrap/discovery or unavailable Git
    head_sha: "<40-hex | UNKNOWN>"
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
  objective: "<one bounded outcome>"
  context: []
  authorization:
    status: "OPERATOR_AUTHORIZED | NOT_AUTHORIZED | NOT_REQUIRED"
    required_for_next_action: true | false
    operator_declaration_ref: "<exact operator message/quote | null>"  # required if OPERATOR_AUTHORIZED
    authorized_operations: []             # required non-empty if OPERATOR_AUTHORIZED
    gated_operations: []
    scope: []                             # allowed repo-relative paths; required non-empty if OPERATOR_AUTHORIZED
    prohibited: []
  acceptance_criteria: []
  required_evidence: []
  stop_conditions: []
  findings: []                            # typed list; see output-contract.md §5
  rulings: []                             # typed list; see output-contract.md §5
  ledger:                                 # optional in LIGHT; mandatory in STANDARD/CRITICAL
    entries_count: 0
    compacted_segments: []
    entries: []
  next_action:
    owner: "TAKER"
    description: "<bounded action>"
  end:                                    # MUST be the final direct key of the envelope
    status: "IN_PROGRESS | AWAITING_OPERATOR | RECOVERY_REQUIRED"  # CLOSED is exclusive to CONSOLIDATOR
    complete: true                        # envelope completion only, never cycle closure
```

**Notes:**
- Never allocate a new `stream_id` silently to avoid collisions; only the operator allocates `stream_id`.
- Investigate and solve before delegating whenever context, access, and capability permit (`investigate → solve → delegate`). Delegate only execution or independent verification that needs another environment or perspective.
- Never infer `OPERATOR_AUTHORIZED` from `AUTO` mode or model judgment.
- On `CRITICAL` handoffs to `REEVALUATOR`, withhold executor rationale until the initial blind verdict (`INITIAL_BLIND`) is sealed.
- Legacy `2.5.0`/`2.5.1` envelopes are read under `legacy_read_only: true` without requiring `4.0.1`-only fields.
