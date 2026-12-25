# TAKER — Return Template 2.5.1

```yaml
bilateral_return:
  serial: "BILAT-YYYYMMDD-NNN"
  protocol: "BILATERAL 2.5.1"
  mode: "AUTO -> GIVER"
  direction: "TAKER -> GIVER"
  sender: "AGENT-A"
  recipient: "..."
  role: "TAKER"
  in_response_to: "BILAT-..."
  status: "..."
  repository:
    name: "owner/repository"
    branch: "..."
    base_sha: "..."
    head_sha: "..."
    upstream: "..."
    ahead_behind: "..."
    working_tree: "CLEAN | DIRTY"
    status_short: []
  authorization_observed: []
  actions_performed: []
  actions_not_performed: []
  files_changed: []
  commits: []
  validation:
    commands: []
    results: []
  findings: []
  residual_risks: []
  next_action:
    owner: "..."
    description: "..."
    authorization_required: true | false
```

State what was actually done. Include failed attempts and side effects. If no files changed, say so explicitly. Do not claim completion beyond the evidence.
