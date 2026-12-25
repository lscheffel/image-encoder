# TAKER — Return Template (`4.0.1`)

> Operational projection of `references/output-contract.md` (SSOT). Do not redefine schemas here.

```yaml
bilateral_return:
  stream_id: "<lowercase-slug>"           # preserved from handoff
  serial: "BILAT-YYYYMMDD-NNN"            # monotonic NNN within stream_id
  protocol: "BILATERAL 4.0.1"
  profile: "LIGHT | STANDARD | CRITICAL"
  mode: "AUTO | EXPLICIT"
  role: "TAKER"
  direction: "TAKER -> REEVALUATOR"       # or TAKER -> CONSOLIDATOR in LIGHT when audit is waived
  sender: "<AGENT_ID>"
  recipient: "<AGENT_ID>"
  in_response_to: "BILAT-YYYYMMDD-NNN"
  status: "<IMPLEMENTATION_READY_FOR_AUDIT | BLOCKED | NO_CHANGES>"
  writer_ownership:
    current_writer: "<AGENT_ID | NONE>"
    transfer_requested: true | false
    previous_writer_stopped: true | false | "NOT_APPLICABLE"
  repository:
    name: "owner/repository"
    branch: "<branch-name>"
    base_sha: "<40-hex | UNKNOWN>"        # UNKNOWN forbidden when claiming verified commit/push
    head_sha: "<40-hex | UNKNOWN>"
    head_changed: true | false
    head_change_reason: "<string | null>" # mandatory if head_changed: true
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
    operator_declaration_ref: "<exact operator message/quote | null>"
    authorized_operations: []
    gated_operations: []
    scope: []
    prohibited: []
  actions_performed: []
  actions_not_performed: []
  files_changed: []
  commits: []
  validation:
    commands: []
    results: []
  residual_risks: []
  findings: []                            # typed list; see output-contract.md §5
  rulings: []                             # typed list; see output-contract.md §5
  ledger:                                 # optional in LIGHT; mandatory in STANDARD/CRITICAL
    entries_count: 0
    compacted_segments: []
    entries: []
  next_action:
    owner: "REEVALUATOR | CONSOLIDATOR"
    description: "<bounded next step>"
  end:                                    # MUST be the final direct key of the envelope
    status: "IN_PROGRESS | AWAITING_OPERATOR | RECOVERY_REQUIRED"  # CLOSED is exclusive to CONSOLIDATOR
    complete: true                        # envelope completion only, never cycle closure
```

**Notes:**
- Report only actions, commands, and outputs actually observed. Include failed attempts and side effects.
- Do not rediscover or reopen previously adjudicated decisions without material contrary evidence.
- Path lists in `worktree_state` detect path disappearance/addition/moves, not byte-for-byte content integrity.
- Use `RECOVERY_REQUIRED` only for failed input envelopes (`TRUNCATED`, `MISSING_END_KEY`, `MALFORMED_YAML`); use `AWAITING_OPERATOR` for stream divergence, lost serial, or ambiguous sequence.
