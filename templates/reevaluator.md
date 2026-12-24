# REEVALUATOR — Independent Audit Template 2.5.1

```yaml
bilateral_audit:
  serial: "BILAT-YYYYMMDD-NNN"
  protocol: "BILATERAL 2.5.1"
  mode: "AUTO -> CONSOLIDATOR"
  direction: "REEVALUATOR -> CONSOLIDATOR"
  sender: "REEVALUATOR"
  recipient: "..."
  role: "REEVALUATOR"
  in_response_to: "BILAT-..."
  status: "AUDIT_COMPLETE | AUDIT_BLOCKED"
  target:
    repository: "owner/repository"
    branch: "..."
    base_sha: "..."
    head_sha: "..."
    diff_scope: []
    worktree_state: "..."
  independence:
    read_only: true
    files_modified: false
  criteria: []
  findings:
    - id: "AUD-001"
      severity: "BLOCKER | MATERIAL | MINOR | NIT"
      evidence: "Exact path/line/command/result"
      impact: "..."
      disposition: "..."
  verified_requirements: []
  unverified_requirements: []
  overall_assessment: "..."
  next_action:
    owner: "CONSOLIDATOR"
    description: "..."
```

Audit the exact immutable target. Do not modify the target. If the branch or commit changes during review, stop and establish a new target. Findings must be evidence-based and proportional.
