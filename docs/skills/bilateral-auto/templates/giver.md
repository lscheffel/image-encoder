---
bilateral:
  protocol: BILATERAL
  version: "2.5.0"
  schema: "2.1"
  artifact: handoff
  mode: AUTO
  role: GIVER
  profile: null
  serial: null
  sender: null
  recipient: null
  direction: null
  in_response_to: null
  status: awaiting-recipient
  subject: "<subject>"
  objective: "<observable result>"
  entry_state: "<verified state>"
  scope: {included: [], excluded: []}
  acceptance_criteria: []
  preexisting_decisions: []
  proposals: []
  authorization: {permitted: [], prohibited: [], stop_conditions: []}
---
# GIVER — Mission / Thesis Handoff
## Operator intent and objective
State requested outcome, observed problem, and one primary objective. Do not silently substitute a preferred solution.
## Verified entry state
List facts, inspected evidence, refs/paths/hashes, constraints, dependencies, and unknowns. For repositories include remote, branch, full HEAD, upstream/divergence, dirty/untracked state, and other known workspaces.
## Scope and acceptance
Define inclusions/exclusions, required acceptance criteria, optional improvements, and deliverables.
## Thesis / mission
Present diagnosis, design, or bounded task. Separate fact, inference, hypothesis, proposal, decision, recommendation, and unknown.
## Authorization
Enumerate permitted/prohibited operations. For Git distinguish inspect, edit, test, commit, push, merge/rebase, release/deploy. Preserve WIP; state stop conditions.
## Request to recipient
Specify work, independent checks, return artifacts, and what must remain unchanged. Require live-state verification before writing.
**Close:** issue handoff and yield; do not assume recipient has started or completed work.
