---
bilateral:
  protocol: BILATERAL 2.5.0
  schema: "2.1"
  profile: software-git-linear
  exchange_profile: chatgpt-gemini
  mode: AUTO
  role: GIVER
  artifact: handoff
  serial: "BILAT-YYYYMMDD-001"
  sender: CHATGPT
  recipient: GEMINI
  direction: "CHATGPT -> GEMINI"
  status: awaiting-recipient
  subject: "Implement one bounded feature on the active development branch"
  objective: "Implement specified behavior, validate it, and return reproducible evidence."
  entry_state: "Illustrative only; recipient must inspect actual repository before action."
  scope:
    included: ["Inspect current state", "Implement agreed feature", "Run agreed validation", "Report exact Git state"]
    excluded: ["Unrelated refactors", "Parallel worktrees", "New branches", "PR creation", "Merge to main", "Release/deployment"]
  acceptance_criteria:
    - "Repository, branch, full HEAD, upstream, and worktree verified before editing."
    - "Existing dirty/untracked work preserved."
    - "Only scoped files changed."
    - "Required tests pass and exact commands/environment are reported."
    - "Return includes full HEAD, changed paths, and commit/push status."
  preexisting_decisions: ["Use the existing active development branch; do not create another branch."]
  proposals: []
  authorization:
    permitted: ["Read repository", "Edit scoped files", "Run specified tests"]
    prohibited: ["Commit", "Push", "Checkout/switch", "Merge/rebase", "Reset/clean/stash", "Create worktree/branch/PR", "Release/deploy"]
    stop_conditions: ["Repository/branch/HEAD differs from handoff", "Unexpected WIP collision", "Scope expansion or risky dependency", "Destructive action appears necessary"]
---
# Mission
Illustrative only; not a live authorization. Verify remote URL, branch, full HEAD, upstream, and worktree. If dirty, identify pre-existing changes and avoid overwriting them. Do not use pull as a synchronization substitute: fetch, compare intended refs, then request authorization before integration.

Work only on the stated objective. Prefer the smallest architecture-consistent change. Run agreed focused tests and relevant regression checks. Do not commit or push unless separately authorized.

## Required return
Use the ChatGPT↔Gemini `bilateral_return` envelope. Report inspected paths/refs, commands actually executed, changed files, test outcomes, full Git state, and deviations. If state differs materially, stop before editing and return `NEEDS_OPERATOR_DECISION`.
