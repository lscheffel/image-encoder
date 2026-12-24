---
protocol: BILATERAL
version: 2.4.0
artifact: output-contract
status: normative
---
# Output Contract

## 1. General rules
- Formal transfers use Markdown with valid YAML frontmatter.
- Keep output proportionate; prefer concise, actionable handoffs over conversational summaries.
- Every substantial artifact records actual mode (`AUTO`/`EXPLICIT`) and exactly one role (`GIVER`/`TAKER`/`REEVALUATOR`/`CONSOLIDATOR`).
- Handoffs must be self-contained without copying the entire history.
- Omit irrelevant/empty fields; never invent values. Use null, UNKNOWN, or an explicit limitation.
- Distinguish FACT, EVIDENCE, INFERENCE, HYPOTHESIS, ASSUMPTION, PROPOSAL, DECISION, RECOMMENDATION, UNKNOWN.
- Do not expose private chain-of-thought; provide conclusions and verifiable rationale.

## 2. Generic handoff frontmatter
Adapt this schema; profiles may add routing/serial fields but must not alter core meanings.
```yaml
bilateral:
  protocol: BILATERAL
  version: "2.4.0"
  schema: "2.0"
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
  subject: "<short subject>"
  objective: "<expected result>"
  entry_state: "<actual state>"
  scope: {included: [], excluded: []}
  preexisting_decisions: []
  proposals: []
  unknowns: []
  authorization:
    permitted: []
    prohibited: []
    stop_conditions: []
```

## 3. ChatGPT↔Gemini return envelope
Every formal return in this profile MUST use a YAML object named `bilateral_return`:
```yaml
bilateral_return:
  serial: "BILAT-YYYYMMDD-NNN"
  protocol: "BILATERAL 2.4.0"
  profile: "chatgpt-gemini"
  mode: "AUTO"
  role: "TAKER"
  direction: "GEMINI -> CHATGPT"
  sender: "GEMINI"
  recipient: "CHATGPT"
  status: "<result status>"
  in_response_to: "BILAT-YYYYMMDD-NNN"
```
The envelope is the YAML key; additional fields and Markdown sections follow. Direction and sender/recipient must agree. `in_response_to` identifies the handoff answered. Return serial is next in the continuous profile sequence.
Other model pairs define their own envelope. Do not impose this envelope, model names, or odd/even allocation on unrelated deployments.

## 4. Content requirements
Include as relevant: objective/state/scope/exclusions/constraints/acceptance criteria; exact paths/URLs/refs, versions/hashes/access assumptions; prior decisions versus proposals and approval status; evidence provenance and whether inspected/researched/executed; findings/severity/consequence/disposition; alternatives/trade-offs/uncertainty/dependencies/blockers; authorization/stop conditions; next action and expected return.
For repository work, include repository, branch, base, HEAD, upstream divergence, dirty/untracked state, changed paths, commit/push/merge status. Never include secrets.

## 5. Suggested return statuses
`COMPLETE`, `COMPLETE_WITH_RESERVATIONS`, `PARTIAL`, `BLOCKED`, `NEEDS_OPERATOR_DECISION`, `INSUFFICIENT_EVIDENCE`, `NO_CHANGE_REQUIRED`, `REJECTED`. Do not report COMPLETE if required objectives remain unfulfilled.

## 6. Final validation
1. YAML parses; version/schema consistent.
2. Mode/role valid and not conflated.
3. Sender/recipient/direction/serial/correlation agree with profile.
4. Recipient can understand task without hidden context.
5. Facts/evidence/inferences/proposals/decisions/unknowns distinguishable.
6. Paths/refs/hashes/branch/Git state exact where relevant.
7. Tests/actions reported only if performed.
8. Authorization/stop conditions explicit.
9. No proposal represented as approved decision.
10. Next action and expected return clear.
