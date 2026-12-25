# BILATERAL AUTO — Output Contract 2.5.1

## Required envelope

`bilateral_message` is the conceptual envelope. The role-specific roots used by the templates (`bilateral_handoff`, `bilateral_return`, `bilateral_audit`, and `bilateral_adjudication`) specialize this schema for their respective message types. They may add, omit, or rename role-specific payload fields, but must preserve the mandatory identity fields, including `sender` and `recipient`, and all applicable contract rules.

```yaml
bilateral_message:
  serial: "BILAT-YYYYMMDD-NNN"
  protocol: "BILATERAL 2.5.1"
  mode: "AUTO | EXPLICIT"
  direction: "AGENT-A -> AGENT-B"
  sender: "..."
  recipient: "..."
  role: "GIVER | TAKER | REEVALUATOR | CONSOLIDATOR"
  in_response_to: "BILAT-..."
  status: "..."
  repository:
    name: "owner/repository"
    branch: "..."
    base_sha: "..."
    head_sha: "..."
    upstream: "..."
    ahead_behind: "..."
    working_tree: "CLEAN | DIRTY | NOT_CHECKED"
  authorization:
    status: "OPERATOR_AUTHORIZED | NOT_AUTHORIZED | NOT_REQUIRED"
    scope: []
    prohibited: []
  objective: "..."
  actions_performed: []
  actions_not_performed: []
  evidence: []
  findings: []
  validation:
    performed: []
    results: []
  residual_risks: []
  next_action:
    owner: "..."
    description: "..."
    authorization: "..."
```

## Contract rules

1. Preserve serial and response correlation exactly.
2. Full commit SHAs are required for repository evidence.
3. Unknown values must be explicit; never fill gaps with assumptions.
4. Separate observed facts, inferences, technical adjudications, recommendations, and operator decisions.
5. Report tracked, staged, unstaged, and untracked changes separately when relevant.
6. List all performed operations and explicitly state consequential operations not performed.
7. Report failed commands and partial side effects; do not hide them.
8. Do not claim full synchronization from a matching commit alone.
9. Do not claim a test passed unless it was actually run and its result observed.
10. Keep successful logs concise; preserve diagnostic excerpts for failures.
11. The next action must identify an owner and whether operator authorization is needed.
12. For a file-changing task, enumerate changed paths and commit IDs. For a no-change audit, state that no files were modified.
