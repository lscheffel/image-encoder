# Example — Gemini to ChatGPT Return (2.5.1)

```yaml
bilateral_return:
  serial: "BILAT-20261223-102"
  protocol: "BILATERAL 2.5.1"
  mode: "AUTO -> CONSOLIDATOR"
  direction: "GEMINI -> CHATGPT"
  sender: "GEMINI"
  recipient: "CHATGPT"
  role: "TAKER"
  in_response_to: "BILAT-20261223-101"
  status: "IMPLEMENTATION_READY_FOR_AUDIT"
  repository:
    name: "lscheffel/image-encoder"
    branch: "feat/example-objective"
    base_sha: "FULL_BASE_SHA"
    head_sha: "FULL_HEAD_SHA"
    upstream: "origin/feat/example-objective"
    ahead_behind: "0/0"
    working_tree: "CLEAN"
    status_short: []
  authorization_observed:
    - "Scoped file edits and final relevant tests."
  actions_performed:
    - "Implemented approved behavior."
    - "Ran final scoped tests."
  actions_not_performed:
    - "No commit, push, merge, or release."
  files_changed: ["src/example.py", "tests/test_example.py"]
  commits: []
  validation:
    commands: ["uv run --extra dev pytest -q tests/test_example.py"]
    results: ["PASS"]
  findings: []
  residual_risks: []
  next_action:
    owner: "CHATGPT"
    description: "Independently audit the exact diff read-only."
    authorization_required: false
```
