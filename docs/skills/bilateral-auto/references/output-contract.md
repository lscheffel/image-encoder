---
protocol: BILATERAL
version: 2.5.0
schema: "2.1"
artifact: output-contract
status: normative
---

# BILATERAL Output Contract

## 1. General requirements

- Formal handoffs, returns, adjudications, and consolidations use Markdown with valid YAML frontmatter.
- The YAML root key is bilateral for a handoff or role artifact, and bilateral_return for a correlated return in a profile that defines that envelope.
- Record actual mode (AUTO or EXPLICIT) and exactly one operational role (GIVER, TAKER, REEVALUATOR, or CONSOLIDATOR).
- Keep transfers self-contained and proportionate. Omit irrelevant fields; do not omit material state or authorization.
- Use null, UNKNOWN, or a direct limitation instead of inventing values.
- Distinguish FACT, EVIDENCE, INFERENCE, HYPOTHESIS, ASSUMPTION, PROPOSAL, RECOMMENDATION, DECISION, and UNKNOWN.
- Do not expose private chain-of-thought. Supply conclusions and verifiable rationale.
- Version, schema, envelope, and profile fields must agree.

## 2. Generic handoff envelope

Adapt this structure. Profiles may add routing, serial, and provenance fields but must not change core meanings.

~~~yaml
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
  subject: "<short subject>"
  objective: "<expected outcome>"
  entry_state: "<observed state>"
  scope:
    included: []
    excluded: []
  constraints: []
  acceptance_criteria: []
  preexisting_decisions: []
  proposals: []
  unknowns: []
  authorization:
    permitted: []
    prohibited: []
    stop_conditions: []
  expected_return:
    required: []
    format: markdown-yaml
~~~

## 3. ChatGPT↔Gemini return envelope

Every formal return in the chatgpt-gemini profile MUST use the YAML root key bilateral_return:

~~~yaml
bilateral_return:
  serial: "BILAT-YYYYMMDD-NNN"
  protocol: "BILATERAL 2.5.0"
  schema: "2.1"
  profile: "chatgpt-gemini"
  mode: "AUTO"
  role: "TAKER"
  direction: "GEMINI -> CHATGPT"
  sender: "GEMINI"
  recipient: "CHATGPT"
  status: "COMPLETE_WITH_RESERVATIONS"
  in_response_to: "BILAT-YYYYMMDD-NNN"
  summary: "<accurate outcome>"
  inspected: []
  researched: []
  executed: []
  findings: []
  retained_positions: []
  changed_positions: []
  rejected_positions: []
  unresolved: []
  artifacts_changed: []
  git:
    repository: null
    branch: null
    base: null
    head: null
    upstream: null
    upstream_head: null
    ahead: null
    behind: null
    working_tree: "not-inspected"
    changed_paths: []
    writer_released: true
    commit: false
    push: false
    merge: false
  authorization_deviations: []
  next_recommendation: null
~~~

The envelope is the YAML key. Direction, sender, and recipient must agree. in_response_to identifies the exact handoff. The serial is the next confirmed serial in the profile sequence. Other model pairs define their own envelope and allocation; do not impose ChatGPT, Gemini, or odd/even serial rules on unrelated deployments.

## 4. Repository state capsule

For a Git task, include a compact state capsule in a handoff or return. Use exact values only:

~~~yaml
git:
  repository: "owner/name"
  remote: "origin"
  branch: "feature-or-task-branch"
  base: "main"
  head: "<full-commit-sha>"
  upstream: "origin/feature-or-task-branch"
  upstream_head: "<full-commit-sha-or-null>"
  ahead: 0
  behind: 0
  working_tree: "clean" # clean | dirty | not-inspected
  changed_paths: []
  writer: "GEMINI" # CHATGPT | GEMINI | OPERATOR | NONE
  writer_released: true
  last_fetch_observed_at: "<timestamp-or-null>"
~~~

Rules:
- Use the full commit SHA, not an abbreviated display SHA, when correlation or synchronization matters.
- ahead is the number of local commits absent from upstream; behind is the number of upstream commits absent locally.
- working_tree: clean requires actual inspection of tracked and untracked changes.
- writer_released: true means the sender will make no more writes to that shared branch/checkout until ownership is reassigned.
- A remote commit does not include another agent's uncommitted work.
- If a field was not checked, use null or not-inspected; do not infer it.

## 5. Required content by artifact

### Handoff
Include objective, entry state, scope/exclusions, constraints, acceptance criteria, pre-existing decisions, proposals, unknowns, authorization, stop conditions, recipient, and expected return. For Git, include the state capsule and explicitly assign or release the writer.

### Return
Include status, correlation, summary, actual inspection/research/execution, material findings, evidence, consequences, retained/changed/rejected/unresolved positions, artifacts changed, validation performed, limitations, authorization deviations, next recommendation, and updated Git state where applicable.

### Adjudication
Disposition each material finding: accepted, partially accepted, rejected, deferred, or unresolved. State the adjudicated position, rationale, confidence, residual risks, and any required operator decision. Do not convert a recommendation into approval.

### Consolidation
Identify source handoffs/returns, approved decisions, conditional decisions, proposals, open items, validation, and execution boundary. Preserve traceability and approval status.

## 6. Status vocabulary

Suggested statuses:
- COMPLETE
- COMPLETE_WITH_RESERVATIONS
- PARTIAL
- BLOCKED
- NEEDS_OPERATOR_DECISION
- INSUFFICIENT_EVIDENCE
- NO_CHANGE_REQUIRED
- REJECTED

Do not report COMPLETE when required objectives, acceptance criteria, or material checks remain unfulfilled. State whether the task is complete locally, committed, pushed, merged, released, or deployed; these are not interchangeable.

## 7. Evidence and validation reporting

For every material claim, identify its basis: direct inspection, tool output, command, test, reliable external source, prior decision, or inference. For tests/checks, use:
- PASS: actually executed and passed;
- FAIL: actually executed and failed;
- BLOCKED: attempted but blocked by a stated cause;
- NOT_RUN: not executed;
- STALE: result predates material changes and no longer validates the current state.

Report command, scope, result, and relevant commit when material. Do not paste extensive successful logs. Include concise excerpts for failures.

## 8. Final validation

Before sending a formal artifact, verify:
1. YAML parses and the version/schema are consistent.
2. Root envelope matches artifact type and profile.
3. Mode and one operational role are valid and not conflated.
4. Sender, recipient, direction, serial, and correlation agree.
5. The recipient can act without hidden context.
6. Facts, evidence, inferences, hypotheses, assumptions, proposals, recommendations, decisions, and unknowns remain distinct.
7. Paths, refs, hashes, full HEAD, branch, and Git state are exact where relevant.
8. Working-tree cleanliness is claimed only after inspection.
9. Tests and actions are reported only if actually performed.
10. Authorization, stop conditions, and write ownership are explicit.
11. No proposal is represented as approved.
12. The next action and expected return are unambiguous.
