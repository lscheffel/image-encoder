# GIVER — Handoff Template 2.5.1

```yaml
bilateral_handoff:
  serial: "BILAT-YYYYMMDD-NNN"
  protocol: "BILATERAL 2.5.1"
  mode: "AUTO | EXPLICIT"
  direction: "GIVER -> TAKER"
  sender: "AGENT-A"
  recipient: "..."
  role: "GIVER"
  status: "READY_FOR_TAKE"
  in_response_to: "BILAT-..."
  repository:
    name: "owner/repository"
    branch: "..."
    base_sha: "..."
    head_sha: "..."
    upstream: "..."
    ahead_behind: "..."
    working_tree: "CLEAN | DIRTY"
  objective: "One bounded outcome"
  context: []
  scope:
    allowed_paths: []
    non_goals: []
    prohibited_changes: []
  authorization:
    status: "OPERATOR_AUTHORIZED | NOT_AUTHORIZED"
    allowed_operations: []
    gated_operations: []
  acceptance_criteria: []
  required_evidence: []
  synchronization_commands: |
    git status --short
    git branch --show-current
    git rev-parse HEAD
    git remote -v
    git fetch origin
    git status -sb
  stop_conditions: []
  next_action:
    owner: "TAKER"
    description: "..."
```

Include enough context for the recipient to act without relying on unstated chat history. Do not authorize beyond the operator's actual instruction.
