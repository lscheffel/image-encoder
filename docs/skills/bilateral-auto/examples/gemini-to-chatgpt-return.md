# Example — Gemini to ChatGPT Return (`4.0.1`, Illustrative)

> **Illustrative example only.** All SHAs, paths, command outputs, and findings below are synthetic placeholders and do **not** represent real execution facts. Schema authority: `references/output-contract.md`.

```yaml
bilateral_return:
  stream_id: "bilat-example-stream"
  serial: "BILAT-20261224-102"
  protocol: "BILATERAL 4.0.1"
  profile: "STANDARD"
  mode: "AUTO"
  role: "TAKER"
  direction: "TAKER -> REEVALUATOR"
  sender: "GEMINI"
  recipient: "CHATGPT"
  in_response_to: "BILAT-20261224-101"
  status: "IMPLEMENTATION_READY_FOR_AUDIT"
  writer_ownership:
    current_writer: "NONE"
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
      status: "DIRTY"
      staged: []
      unstaged: ["src/example.py", "tests/test_example.py"]
      untracked: []
      preexisting_wip_preserved: true
  authorization:
    status: "OPERATOR_AUTHORIZED"
    required_for_next_action: false
    operator_declaration_ref: "example-operator-approval-message-ref"
    authorized_operations: ["edit_allowed_paths", "run_final_relevant_tests"]
    gated_operations: ["commit", "push", "merge", "release"]
    scope: ["src/example.py", "tests/test_example.py"]
    prohibited: ["api_breaking_changes", "unrelated_refactoring"]
  actions_performed:
    - "Implemented illustrative behavior in scoped files."
    - "Executed scoped validation (synthetic example)."
  actions_not_performed:
    - "No commit, push, merge, release, or global skill sync."
  files_changed: ["src/example.py", "tests/test_example.py"]
  commits: []
  validation:
    commands: ["uv run --extra dev pytest -q tests/test_example.py"]
    results: ["PASS (illustrative)"]
  residual_risks:
    - "Path lists confirm path presence only, not byte-for-byte integrity (Level 4)."
  findings:
    - id: "AUD-001"
      linked_from: null
      severity: "MINOR"
      classification: "IMPROVEMENT"
      claim: "Optional docstring example could be clarified (illustrative)."
      evidence: "src/example.py:12 (synthetic)"
      impact: "Low; no behavioral impact."
      status: "OPEN"
      authored_by: "GEMINI"
      implemented_by: null
      verified_by: null
  rulings: []
  ledger:
    entries_count: 3
    compacted_segments: []
    entries:
      - entry_id: "LED-002"
        seq: 2
        event_type: "writer_transferred"
        actor: "GEMINI"
        serial: "BILAT-20261224-102"
        reason: "Executor stopped writing and released ownership for read-only audit."
        from_writer: "GEMINI"
        to_writer: "NONE"
        previous_writer_stopped: true
      - entry_id: "LED-003"
        seq: 3
        event_type: "finding_opened"
        actor: "GEMINI"
        serial: "BILAT-20261224-102"
        reason: "Record illustrative non-blocking finding without hiding OPEN state."
        ref_id: "AUD-001"
        severity: "MINOR"
        claim: "Optional docstring example could be clarified (illustrative)."
  next_action:
    owner: "REEVALUATOR"
    description: "Independently audit the exact diff read-only."
  end:
    status: "IN_PROGRESS"                 # complete: true does NOT close the cycle; only CONSOLIDATOR emits CLOSED
    complete: true
```

---

## Diagnostic Separation Reminder (`DEC-FINAL-001` / `DEC-FINAL-002`)

- **`end.status: RECOVERY_REQUIRED`:** used **only** for failed input envelopes classified distinctly as `TRUNCATED`, `MISSING_END_KEY`, or `MALFORMED_YAML` (preserve raw partial payload; no retroactive validation without recorded recovery under a new serial).
- **`end.status: AWAITING_OPERATOR`:** used for **stream divergence, lost serial, or ambiguous sequence** (and any missing operator authority or conflict requiring human decision).
