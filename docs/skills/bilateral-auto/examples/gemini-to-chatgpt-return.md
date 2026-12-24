---
bilateral_return:
  serial: "BILAT-YYYYMMDD-002"
  protocol: "BILATERAL 2.5.0"
  schema: "2.1"
  profile: "software-git-linear"
  exchange_profile: "chatgpt-gemini"
  mode: AUTO
  role: TAKER
  direction: "GEMINI -> CHATGPT"
  sender: GEMINI
  recipient: CHATGPT
  status: COMPLETE_WITH_RESERVATIONS
  in_response_to: "BILAT-YYYYMMDD-001"
  summary: "Illustrative return; no repository files changed."
  inspected: ["Repository identity, branch, HEAD, upstream, and working tree"]
  executed: ["Read-only status and synchronization checks only"]
  findings: []
  preserved_positions: ["No branch switch, integration, or destructive action."]
  changed_positions: []
  unresolved: ["Replace placeholders with observed evidence."]
  artifacts_changed: []
  git:
    repository: "owner/repository"
    branch: "feature/example"
    head: "<full SHA>"
    upstream: "origin/feature/example"
    ahead_behind: "0 0"
    working_tree: "clean"
    commit: false
    push: false
    merge: false
  authorization_deviations: []
  next_recommendation: "ChatGPT adjudicates evidence and issues next handoff if required."
---
# Return
Structural example only. Replace placeholders with observed facts. Distinguish inspected state from executed operations. Matching HEAD does not prove a clean tree. The receiver adjudicates; this return does not approve itself.
