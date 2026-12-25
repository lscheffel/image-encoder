# BILATERAL AUTO — Relay Flow & Transition Rules (`4.0.1`)

> Defines role transitions, sequential blind-first-pass disclosure (`DEC-002`), writer ownership transfer, truncation/recovery, and explicit closure. Schemas live exclusively in `references/output-contract.md`.

---

## 1. Standard cycle flow (`investigate → solve → delegate → execute → audit → consolidate`)

1. **`investigate` & `solve` (`GIVER`):** examine existing decisions and primary evidence and formulate the solution before delegating whenever context, access, and capability permit.
2. **`delegate` (`GIVER → TAKER`):** delegate only work requiring another environment, tool, local execution, or independent verification.
3. **`execute` (`TAKER`):** execute the bounded plan without rediscovering or reopening adjudicated decisions unless material contrary evidence appears.
4. **`audit` (`REEVALUATOR`):** perform an independent, risk-proportional read-only audit of the immutable target (preserving sequential *blind first pass* per §2). One consolidated corrective round is the standard; open another only for a critical/material defect or demonstrable regression.
5. **`consolidate` (`CONSOLIDATOR`):** close from existing evidence without duplicating prior stages. Close once no known critical/material defect remains in scope.

```mermaid
flowchart TD
    B["Bootstrap\n(in_response_to: null)"] --> G["GIVER\nbilateral_handoff"]
    G --> T["TAKER\nbilateral_return"]
    T --> R["REEVALUATOR\nbilateral_audit (read-only)"]
    R --> C["CONSOLIDATOR\nbilateral_adjudication"]
    C -->|Accepted & complete| X["CLOSED\n(end.status: CLOSED)"]
    C -->|Correction needed| G
    C -->|Needs operator| H["HALT\n(end.status: AWAITING_OPERATOR)"]
    H -->|Explicit operator decision| G
```

### Allowed role transitions

| From | To | Condition |
| :--- | :--- | :--- |
| *(bootstrap)* | `GIVER` | Initial mission envelope with operator-allocated `stream_id` and `in_response_to: null` (`end.status: IN_PROGRESS`) |
| `GIVER` | `TAKER` | Valid complete handoff preserving `stream_id`, with clear scope and authorization (`end.status: IN_PROGRESS`) |
| `TAKER` | `REEVALUATOR` | Completed return preserving `stream_id`, ready for independent audit (`end.status: IN_PROGRESS`) |
| `TAKER` | `CONSOLIDATOR` | Allowed in `LIGHT` profile when separate audit is waived (`end.status: IN_PROGRESS`) |
| `REEVALUATOR` | `CONSOLIDATOR` | Completed blind or post-disclosure audit (`end.status: IN_PROGRESS`) |
| `CONSOLIDATOR` | `GIVER` | Bounded follow-up handoff preserving `stream_id` (next unit or targeted correction; `end.status: IN_PROGRESS`) |
| `CONSOLIDATOR` | `CLOSED` | All acceptance criteria met and material findings dispositioned (`end.status: CLOSED`) |
| *any role* | `AWAITING_OPERATOR` | Missing authority, divergence, collision, or unresolved trade-off (`end.status: AWAITING_OPERATOR`) |
| *any role* | `RECOVERY_REQUIRED` | Received `TRUNCATED`, `MISSING_END_KEY`, or `MALFORMED_YAML` envelope (`end.status: RECOVERY_REQUIRED`) |

Disallowed transitions (for example `TAKER` self-adjudicating to `CLOSED` in `STANDARD`/`CRITICAL`, or `REEVALUATOR` editing files) are protocol violations.

---

## 2. Sequential blind-first-pass disclosure (`DEC-002`)

Required in `CRITICAL` (and when requested in `STANDARD`):

1. **Step 1 — Package blind target:** `GIVER`/`CONSOLIDATOR` sends `target` (`repository`, `branch`, `base_sha`, `head_sha`, `diff_scope`, typed `worktree_state`), acceptance criteria, and primary evidence pointers. **Exclude** executor prose justifications, persuasive framing, and self-scores.
2. **Step 2 — Seal initial blind verdict:** `REEVALUATOR` inspects the target read-only and returns `bilateral_audit` with `blind_first_pass.stage: "INITIAL_BLIND"` and `rationale_withheld_until_verdict: true`.
3. **Step 3 — Disclose executor rationale:** only after Step 2 is recorded in the stream may the executor's rationale or rebuttal be shared.
4. **Step 4 — Optional post-disclosure addendum:** if `REEVALUATOR` revises any finding after reading rationale, it emits a **new** serial with `blind_first_pass.stage: "POST_DISCLOSURE"` and explicit ledger events (`finding_reclassified` / `finding_status_changed` / `finding_linked`) preserving Step 2's original records intact.

---

## 3. Writer ownership transfer

- Exactly one agent holds write ownership at a time.
- Transfer occurs **only** via an explicit envelope containing:
  - `writer_ownership.transfer_requested: true`
  - `writer_ownership.previous_writer_stopped: true`
  - `ledger` event `writer_transferred` (`from_writer`, `to_writer`, `previous_writer_stopped: true`).
- If `previous_writer_stopped` is `false` or unknown, the recipient **MUST HALT** and must not write.

---

## 4. Truncation & recovery protocol (`DEC-009`, `CORR-U1-003`)

1. **Detection:** before acting on any envelope, verify both lexical and parsed `end` termination and classify any failure using the exact diagnostic code from `references/output-contract.md` §1:
   - `TRUNCATED` — stream interrupted before envelope completion;
   - `MISSING_END_KEY` — parseable YAML mapping containing `bilateral_*`, but lacking `end` as the final direct key of that envelope mapping (absent, nested elsewhere, on the outer mapping, or followed by another sibling key);
   - `MALFORMED_YAML` — syntax error preventing YAML parsing.
2. **On failure:** do **NOT** collapse the three codes, guess missing fields, execute partial instructions, or allocate a conflicting serial. Preserve the partial raw payload and historical record intact, emit `end.status: RECOVERY_REQUIRED` naming the exact diagnostic code and `(stream_id, serial)` if readable, and request explicit recovery/retransmission. A subsequent continuation envelope must **not** retroactively validate truncated content without recording the recovery.
3. **On stream divergence or lost serial:** pause writes, inspect the latest confirmed `(stream_id, serial)` and Git state read-only, and emit `end.status: AWAITING_OPERATOR` until operator confirmation (`DEC-001`).

---

## 5. Explicit closure

A cycle closes only when `CONSOLIDATOR` emits:
- `status: "ACCEPTED"` or `"ACCEPTED_WITH_RESIDUALS"`,
- every `BLOCKER`/`MATERIAL` finding dispositioned (`RESOLVED`, `ACCEPTED_RESIDUAL` with operator/evidence basis, or `REJECTED` with evidence),
- `repository` state fully reported (`UNKNOWN` forbidden in `STANDARD`/`CRITICAL` closures),
- `end.status: "CLOSED"` and `end.complete: true` (`IN_PROGRESS`, `AWAITING_OPERATOR`, and `RECOVERY_REQUIRED` are strictly non-terminal).
