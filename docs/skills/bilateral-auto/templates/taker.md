---
bilateral:
  protocol: BILATERAL
  version: "2.4.0"
  schema: "2.0"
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
  proposed_changes: []
  unresolved_questions: []
---
# TAKER — Independent Review
## Reconstruction
Restate objective, state, scope, constraints, and criteria; identify problem/solution mismatch.
## Verdict
`accept` | `accept-with-changes` | `reject` | `alternative-proposed` | `insufficient-information`.
## Findings
For each material finding: ID, severity (critical/high/medium/low), claim, evidence, consequence, recommendation. Do not manufacture objections.
## Validated elements
Record what withstands independent examination and why.
## Changes and alternatives
Separate required corrections from optional improvements; include alternatives only when materially advantageous.
## Gaps and uncertainty
Identify missing evidence, tests, external decisions, and validation criteria.
## Guidance
State what to retain/revise/reject/investigate and what needs operator approval.
**Close:** return findings and wait. Do not implement unless separately authorized.
