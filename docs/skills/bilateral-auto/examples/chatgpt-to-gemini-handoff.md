---
bilateral:
  protocol: BILATERAL 2.5.0
  schema: "2.1"
  profile: chatgpt-gemini
  mode: AUTO
  role: GIVER
  artifact: handoff
  serial: "BILAT-YYYYMMDD-001"
  sender: CHATGPT
  recipient: GEMINI
  direction: "CHATGPT -> GEMINI"
  status: awaiting-recipient
  subject: "Illustrative bounded repository review"
  objective: "Independently evaluate the proposal and return evidence-backed findings."
  entry_state: "A proposal is supplied; repository writes are not authorized."
  scope:
    included: ["Inspect named files", "Identify material risks", "Propose bounded alternatives"]
    excluded: ["Modify repository", "Commit", "Push", "Merge", "Create worktree"]
  preexisting_decisions: []
  proposals: ["Evaluate option A against option B"]
  unknowns: []
  git:
    repository: "owner/repository"
    remote: "origin"
    branch: "feature/example-objective"
    base: "main"
    head: "<full-sha>"
    upstream: "origin/feature/example-objective"
    upstream_head: "<full-sha>"
    ahead: 0
    behind: 0
    working_tree: clean
    changed_paths: []
    writer: NONE
    writer_released: true
  authorization:
    permitted: ["Read supplied material", "Inspect repository state", "Reason and report"]
    prohibited: ["Write files", "Run side-effecting commands", "Commit", "Push", "Publish changes"]
    stop_conditions: ["Missing source material", "Branch or HEAD mismatch", "Unexpected private data or external cost"]
  expected_return:
    required: ["Inspected sources", "Material findings with evidence", "Git state", "Unresolved items"]
    format: markdown-yaml
---
# Mission

Review the supplied proposal independently. Separate facts from inferences and recommendations. Do not assume access to files, local working-tree changes, or tools not explicitly available.

Before any repository write (not authorized in this example), verify the actual branch, full HEAD, upstream divergence, working-tree state, and writer ownership. Report access failures rather than guessing.

## Required return

Use the profile's bilateral_return envelope. Correlate through in_response_to. Report only evidence actually inspected and work actually performed. A return does not approve itself. Serial values are illustrative, not live sequence state.
