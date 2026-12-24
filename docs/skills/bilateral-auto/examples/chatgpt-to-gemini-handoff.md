---
bilateral:
  protocol: BILATERAL 2.4.0
  schema: "2.0"
  profile: chatgpt-gemini
  mode: AUTO
  role: GIVER
  artifact: handoff
  serial: "BILAT-YYYYMMDD-001"
  sender: CHATGPT
  recipient: GEMINI
  direction: "CHATGPT -> GEMINI"
  status: awaiting-recipient
  subject: "Illustrative bounded review"
  objective: "Independently evaluate the proposal and return evidence-backed findings."
  entry_state: "Existing proposal supplied; no implementation authorized."
  scope:
    included: ["Review proposal", "Identify material risks", "Suggest alternatives"]
    excluded: ["Modify repository", "Commit", "Push", "Merge"]
  preexisting_decisions: []
  proposals: ["Evaluate option A against option B"]
  authorization:
    permitted: ["Read supplied material", "Reason and report"]
    prohibited: ["Write files", "Run side-effecting commands", "Publish changes"]
    stop_conditions: ["Missing source material", "Unexpected private data or external cost"]
---
# Mission
Review the supplied proposal independently. Separate facts from inferences and recommendations. Do not assume access to files/systems not explicitly provided; report access failures.
## Required return
Use the profile's `bilateral_return` envelope, correlate through `in_response_to`, report evidence actually inspected, and state an accurate completion status. Serial is illustrative, not live sequence state.
