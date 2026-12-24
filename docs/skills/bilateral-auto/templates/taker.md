---
bilateral:
  protocol: BILATERAL
  version: "2.5.0"
  schema: "2.1"
  artifact: review
  mode: AUTO
  role: TAKER
  profile: null
  serial: null
  sender: null
  recipient: null
  direction: null
  in_response_to: null
  status: awaiting-adjudication
  subject: "<subject>"
  verdict: insufficient-information
  critical_findings: 0
  validated_elements: []
  findings: []
  proposed_changes: []
  unresolved_questions: []
---
# TAKER — Independent Review

## Reconstruction
Restate objective, actual state, scope, constraints, dependencies, and acceptance criteria. Identify any mismatch between the problem and proposed solution.

## Verdict
Use one: accept, accept-with-changes, reject, alternative-proposed, insufficient-information.

## Findings
For each material finding: ID, severity, claim, evidence/source, consequence, confidence, and recommendation. Do not manufacture objections or block on marginal preferences.

## Validated elements
Record what withstands independent examination and why.

## Required changes and alternatives
Separate mandatory corrections from optional improvements. Offer alternatives only when materially safer, simpler, or more effective.

## Repository review
For Git tasks, verify rather than assume branch, full HEAD, upstream divergence, WIP, and writer ownership. Do not write to a shared branch while another actor owns it.

## Gaps and uncertainty
Identify missing evidence, tests, external decisions, access limitations, and validation criteria.

## Guidance
State what to retain, revise, reject, or investigate and what requires operator authorization.

**Close:** return findings and wait for adjudication. Do not implement unless separately authorized.
