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
---
# GIVER — Thesis / Mission Handoff

## State and context
Reconstruct actual maturity, artifacts, prior decisions, constraints, and recipient access. Do not assume shared history, local files, branch, or credentials.

## Problem and objective
Separate operator intent, observed problem, and candidate solution. State measurable or inspectable acceptance criteria.

## Scope
List inclusions, exclusions, dependencies, and constraints. For Git tasks, use the normative repository state capsule and identify the active writer.

## Thesis / contribution
Present the proposal, diagnosis, options, or bounded mission appropriate to the stage.

## Evidence and uncertainty
Separate FACT, EVIDENCE, INFERENCE, HYPOTHESIS, ASSUMPTION, PROPOSAL, DECISION, RECOMMENDATION, and UNKNOWN. Cite exact paths, refs, hashes, and source provenance where relevant.

## Authorization and stop conditions
State exactly what may be inspected, changed, executed, committed, pushed, merged, or published. Do not infer permission from the role.

## Request to recipient
Specify requested work, expected return, write ownership transfer/release, and what must remain unchanged.

**Close:** deliver the self-contained handoff. Do not assume the recipient has started or that the task is authorized beyond the stated scope.
