# Example — ChatGPT to Gemini Handoff (2.5.1)

```yaml
bilateral_handoff:
  serial: "BILAT-20261223-101"
  protocol: "BILATERAL 2.5.1"
  mode: "AUTO -> TAKER"
  direction: "CHATGPT -> GEMINI"
  sender: "CHATGPT"
  recipient: "GEMINI"
  role: "GIVER"
  status: "READY_FOR_TAKE"
  in_response_to: "BILAT-20261223-100"
  repository:
    name: "lscheffel/image-encoder"
    branch: "feat/example-objective"
    base_sha: "FULL_BASE_SHA"
    head_sha: "FULL_HEAD_SHA"
    upstream: "origin/feat/example-objective"
    ahead_behind: "0/0"
    working_tree: "CLEAN"
  objective: "Implement only the approved bounded change."
  context:
    - "Read AGENTS.md and GEMINI.md."
    - "Confirm the current writer has stopped."
  scope:
    allowed_paths: ["src/example.py", "tests/test_example.py"]
    non_goals: ["Unrelated refactoring"]
    prohibited_changes: ["No changes to public API"]
  authorization:
    status: "OPERATOR_AUTHORIZED"
    allowed_operations: ["Edit scoped files", "Run final relevant tests"]
    gated_operations: ["Commit", "Push", "Merge", "Release"]
  acceptance_criteria:
    - "Behavior matches the approved contract."
    - "Relevant tests pass."
    - "No unrelated paths change."
  required_evidence:
    - "Exact diff and final full HEAD."
    - "Commands and test outcomes."
  stop_conditions:
    - "Unexpected dirty files or branch movement."
    - "Requirement ambiguity or material architectural conflict."
  next_action:
    owner: "GEMINI"
    description: "Implement, validate at the end of the coherent unit, and return evidence."
```
