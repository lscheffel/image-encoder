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
  proposed_changes: []
  unresolved_questions: []
---
# TAKER — Independent Review
## Reconstruct
Restate objective, operator intent, actual state, scope, constraints, and acceptance criteria. Identify mismatch between problem and proposed solution.
## Verdict
`accept` | `accept-with-changes` | `reject` | `alternative-proposed` | `insufficient-information`. A review verdict is not operator approval.
## Material findings
For each: ID, severity, claim, evidence/source, consequence, confidence, recommendation, required/optional disposition. Do not manufacture objections or inflate severity.
## Validated elements
Record what withstands examination and why. State what was not inspected or could not be verified.
## Alternatives and changes
Separate necessary corrections from optional improvements. Propose alternatives only when materially advantageous.
## Repository and execution audit
For software, independently inspect branch/HEAD/upstream/worktree before writing. Report exact commands/outcomes, WIP preservation, authorization, and test validity.
## Gaps and return
List unresolved evidence, dependencies, tests, and operator decisions. Do not implement unless explicitly authorized.
**Close:** return findings and yield.
