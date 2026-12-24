# Example — ChatGPT to Gemini Handoff (`4.0.1`, Illustrative)

> **Illustrative example only.** All SHAs, paths, and references below are synthetic placeholders and do **not** represent real execution facts. Schema authority: `references/output-contract.md`.

```yaml
bilateral_handoff:
  stream_id: "bilat-example-stream"
  serial: "BILAT-20261224-101"
  protocol: "BILATERAL 4.0.1"
  profile: "STANDARD"
  mode: "AUTO"
  role: "GIVER"
  direction: "GIVER -> TAKER"
  sender: "CHATGPT"
  recipient: "GEMINI"
  in_response_to: null                    # stream bootstrap (first message in bilat-example-stream)
  status: "READY_FOR_TAKE"
  writer_ownership:
    current_writer: "GEMINI"
    transfer_requested: true
    previous_writer_stopped: true
  repository:
    name: "lscheffel/image-encoder"
    branch: "feat/example-objective"
    base_sha: "0000000000000000000000000000000000000001"
    head_sha: "0000000000000000000000000000000000000001"
    head_changed: false
    head_change_reason: null
    upstream: "origin/feat/example-objective"
    ahead_behind: "0/0"
    worktree_state:
      status: "CLEAN"
      staged: []
      unstaged: []
      untracked: []
      preexisting_wip_preserved: "NOT_APPLICABLE"
  objective: "Implement only the approved bounded change (illustrative)."
  context:
    - "Read AGENTS.md and GEMINI.md."
    - "Confirm the previous writer has stopped."
  authorization:
    status: "OPERATOR_AUTHORIZED"
    required_for_next_action: false
    operator_declaration_ref: "example-operator-approval-message-ref"
    authorized_operations: ["edit_allowed_paths", "run_final_relevant_tests"]
    gated_operations: ["commit", "push", "merge", "release"]
    scope: ["src/example.py", "tests/test_example.py"]
    prohibited: ["api_breaking_changes", "unrelated_refactoring"]
  acceptance_criteria:
    - "Behavior matches the approved contract."
    - "Relevant scoped tests pass."
    - "No unrelated paths change."
  required_evidence:
    - "Exact diff and final full 40-hex HEAD."
    - "Commands and test outcomes."
  stop_conditions:
    - "Unexpected dirty files or branch movement."
    - "Stream divergence, lost serial, or ambiguous sequence (emit AWAITING_OPERATOR)."
  findings: []
  rulings:
    - id: "DEC-001"
      authority: "OPERATOR_AUTHORIZED"
      subject: "Scoped implementation authorization"
      decision: "APPROVED"
      rationale: "Explicit operator declaration authorizes the two scoped files only."
      linked_findings: []
  ledger:
    entries_count: 1
    compacted_segments: []
    entries:
      - entry_id: "LED-001"
        seq: 1
        event_type: "ruling_recorded"
        actor: "CHATGPT"
        serial: "BILAT-20261224-101"
        reason: "Record operator-authorized scope for illustrative handoff."
        ref_id: "DEC-001"
        authority: "OPERATOR_AUTHORIZED"
        decision: "APPROVED"
  next_action:
    owner: "TAKER"
    description: "Implement, validate at the end of the coherent unit, and return evidence."
  end:
    status: "IN_PROGRESS"                 # intermediate complete envelope; NOT cycle closure
    complete: true
```

---

## Legacy `2.x` Read-Only Compatibility Note (`DEC-006`)

Historical envelopes declaring `protocol: "BILATERAL 2.5.0"` or `"BILATERAL 2.5.1"` remain readable in `legacy_read_only: true` mode. Validators **must not** require `4.0.1`-only fields (`stream_id`, `profile`, `writer_ownership`, typed `worktree_state`, `ledger`, `end`, `authorization.operator_declaration_ref`) and must report omitted `4.0.1` checks in `skipped_checks[]` instead of silently passing them.

```yaml
# Legacy 2.5.1 snippet (read-only historical record — DO NOT emit for new messages)
bilateral_handoff:
  serial: "BILAT-20261223-101"
  protocol: "BILATERAL 2.5.1"
  sender: "CHATGPT"
  recipient: "GEMINI"
  mode: "AUTO -> TAKER"
  direction: "CHATGPT -> GEMINI"
  role: "GIVER"
  status: "READY_FOR_TAKE"
```
