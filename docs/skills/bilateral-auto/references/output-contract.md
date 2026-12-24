---
protocol: BILATERAL
version: 2.5.0
schema: 2.1
artifact: output-contract
status: normative
---
# Output Contract

## 1. General rules
- Formal handoffs, returns, and adjudications use Markdown with valid YAML frontmatter.
- Keep output proportionate; concise does not mean omitting required evidence.
- Every substantial artifact declares actual mode and exactly one role.
- Handoffs are self-contained; include only context needed to act safely.
- Omit irrelevant fields. Use null/UNKNOWN/explicit limitations rather than invented values.
- Distinguish FACT, EVIDENCE, INFERENCE, HYPOTHESIS, ASSUMPTION, PROPOSAL, DECISION, RECOMMENDATION, UNKNOWN.
- Never expose private chain-of-thought; provide conclusions, evidence, and concise rationale.

## 2. Generic handoff
```yaml
bilateral:
  protocol: BILATERAL
  version: "2.5.0"
  schema: "2.1"
  artifact: handoff
  mode: AUTO
  role: GIVER
  profile: null
  exchange_profile: null
  serial: null
  sender: null
  recipient: null
  direction: null
  in_response_to: null
  status: awaiting-recipient
  subject: "<subject>"
  objective: "<observable outcome>"
  entry_state: "<verified state and evidence>"
  scope: {included: [], excluded: []}
  acceptance_criteria: []
  preexisting_decisions: []
  proposals: []
  unknowns: []
  authorization:
    permitted: []
    prohibited: []
    stop_conditions: []
```

## 3. ChatGPT↔Gemini return envelope
```yaml
bilateral_return:
  serial: "BILAT-YYYYMMDD-NNN"
  protocol: "BILATERAL 2.5.0"
  schema: "2.1"
  profile: "software-git-linear"
  exchange_profile: "chatgpt-gemini"
  mode: AUTO
  role: TAKER
  direction: "GEMINI -> CHATGPT"
  sender: GEMINI
  recipient: CHATGPT
  status: "<accurate status>"
  in_response_to: "BILAT-YYYYMMDD-NNN"
  summary: "<result>"
  inspected: []
  executed: []
  findings: []
  preserved_positions: []
  changed_positions: []
  unresolved: []
  artifacts_changed: []
  git:
    repository: null
    branch: null
    head: null
    upstream: null
    ahead_behind: null
    working_tree: "not inspected"
    commit: false
    push: false
    merge: false
  authorization_deviations: []
  next_recommendation: null
```
Sender/recipient/direction must agree. `in_response_to` identifies the exact handoff answered. Serials are continuous and never restart on sender change.

## 4. Software/Git extension
```yaml
repository_state:
  remote: "<canonical URL without credentials>"
  base_ref: "<agreed base>"
  work_ref: "<active branch or detached SHA>"
  head: "<full SHA>"
  upstream: "<remote tracking ref or null>"
  ahead_behind: "<local ahead, remote ahead>"
  working_tree: clean | dirty | unknown
  changed_paths: []
  untracked_paths: []
  other_workspaces: []
  last_verified_at: "<timestamp with timezone or null>"
execution_plan:
  phases: []
  checkpoint_policy: "<when to commit>"
  validation: []
  integration_plan: null
```
Do not infer upstream or timestamp. A full SHA is required in formal transfers.

## 5. Return requirements
Include as relevant: objective and acceptance status; exact inspected sources/refs; commands/actions actually executed; findings with severity/evidence/consequence/confidence/recommendation/disposition; positions retained/revised/rejected/unresolved; changed artifacts and hashes; tests/environment/failures/skips/limitations; repository state; authorization deviations; next recommendation (not authorization).

## 6. Status vocabulary
`COMPLETE`, `COMPLETE_WITH_RESERVATIONS`, `PARTIAL`, `BLOCKED`, `NEEDS_OPERATOR_DECISION`, `INSUFFICIENT_EVIDENCE`, `NO_CHANGE_REQUIRED`, `REJECTED`. Do not report COMPLETE if required objectives remain unmet.

## 7. Validation
1. YAML parses; protocol/schema versions agree.
2. Mode/role valid and distinct.
3. Routing, serial, and correlation agree with profile.
4. Recipient can act without hidden context and verifies live state.
5. Facts/evidence/inferences/proposals/decisions remain distinct.
6. Paths, refs, hashes, branch, HEAD, upstream, and dirty state are accurate.
7. Inspection is not execution; planned tests are not passed tests.
8. Authorization and stop conditions are explicit.
9. No proposal is represented as operator-approved.
10. Acceptance status and next action are clear.
