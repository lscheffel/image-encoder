# BILATERAL AUTO — Protocol Specification (`4.0.1`)

> Schema definitions live exclusively in `references/output-contract.md` (SSOT). Git and WIP safety rules live in `references/git-collaboration-model.md`. Role transitions and disclosure order live in `references/relay-flow.md`.

---

## 1. Roles (capability-based; no fixed model hierarchy)

Assign roles by **context, access, capability, and independence needed** — not permanently by model name. Follow the canonical flow: `investigate → solve → delegate → execute → audit → consolidate`.

- **`GIVER`:** investigates first, reads existing decisions and primary evidence, and solves the intellectual problem when access permits; delegates only concrete execution requiring another environment/tool or independent verification. Packages one bounded, executable handoff with scope, authorization reference, acceptance criteria, required evidence, and stop conditions.
- **`TAKER`:** verifies repository/WIP state, performs only authorized work, and returns an auditable completion record with exact commands/results/failures. Does **not** rediscover or reopen already-adjudicated decisions without material contrary evidence.
- **`REEVALUATOR`:** independently audits the immutable target (`repo`, `branch`, `base_sha`, `head_sha`, `diff_scope`, `worktree_state`). Strictly read-only against the target. Preserves genuine sequential *blind first pass* (`DEC-002`) before receiving executor rationale.
- **`CONSOLIDATOR`:** closes the cycle from existing results and primary evidence without repeating investigation, execution, or audit. Records adjudications and prepares the next handoff or explicit closure. Cannot manufacture operator authorization.

---

## 2. Modes & profiles

### Modes
- **`AUTO`:** follows prescribed transitions and stop conditions. Does **not** expand permissions.
- **`EXPLICIT`:** performs only the expressly requested action while keeping all safety gates.

### Profiles
- **`LIGHT`:** low-risk docs or read-only checks. Minimal ceremony, 1 final acceptance gate.
- **`STANDARD`** *(default)*: bounded code/test/doc units. Pre-execution and post-audit gates, append-only ledger.
- **`CRITICAL`:** security, persistence, public contracts, releases, or merges to `main`. Requires sequential *blind first pass* (`DEC-002`), full ledger, and distinct `implemented_by` vs `verified_by` for closing `BLOCKER`/`MATERIAL` findings.

---

## 3. Authoritative serial allocation (`DEC-001`)

- Identity key: `(stream_id, serial)` — `stream_id` is mandatory, stable, unique, and matches `^[a-z0-9][a-z0-9._-]{2,63}$` (schema in `references/output-contract.md` §2).
- Serial format: `BILAT-YYYYMMDD-NNN` (`NNN` is zero-padded to at least 3 digits; `1000+` allowed without wrap).
- **Operator-allocated stream:** only the human operator allocates `stream_id`. Continuing a collaboration preserves its `stream_id`; a new independent collaboration receives a new `stream_id`. Agents **MUST NOT** silently create a new `stream_id` to bypass collisions.
- **Scoped uniqueness & concurrency:** within a single `stream_id`, exactly one continuous sequence exists and concurrent agents **MUST NOT** allocate serials independently. Independent streams with distinct `stream_id`s may maintain independent sequences without collision.
- **Turn-based allocation:** only the current active sender emits the next serial in the active `stream_id`; a writer/sender change occurs solely through an explicit handoff/return referencing the previous serial in `in_response_to`.
- **Date as metadata:** `YYYYMMDD` records emission date in the sender's local timezone and is **never** part of the counter or `stream_id`.
- **Strict monotonic `NNN` & non-reuse:** within a `stream_id`, `curr_nnn > prev_nnn` unconditionally — including across date rollover (`BILAT-20261224-099` → `BILAT-20261225-100`, never `BILAT-20261225-001`). Reusing an existing `NNN` in the same `stream_id` is forbidden.
- **Date regression:** if `curr_date < prev_date` (e.g. timezone differences), emit a warning; still reject if `curr_nnn <= prev_nnn`.
- **Declared gaps:** if `curr_nnn > prev_nnn + 1` within the same `stream_id`, the sender must record a `serial_gap_declared` ledger event explaining `expected_serial` and `actual_serial`.

---

## 4. Blind first pass — sequential disclosure (`DEC-002`)

A boolean flag alone does **not** satisfy blind first pass. When required (`CRITICAL`, or explicitly requested in `STANDARD`), information disclosure **MUST** occur in strict sequence:

1. **Phase A — Target & primary evidence only:** `REEVALUATOR` receives only the immutable `target` (SHAs, `diff_scope`, `worktree_state`), acceptance criteria, and primary repository artifacts. Executor persuasion, rationale, and self-assessment are **withheld**.
2. **Phase B — Initial blind verdict:** `REEVALUATOR` records its initial verdict and `findings` (`blind_first_pass.stage: "INITIAL_BLIND"`).
3. **Phase C — Disclosure of executor rationale:** only **after** Phase B is sealed may the executor's rationale/explanation be disclosed.
4. **Phase D — Post-disclosure revision (if any):** any change to a finding or verdict after seeing the executor's rationale **MUST** be emitted as a new envelope (`blind_first_pass.stage: "POST_DISCLOSURE"`) with an explicit ledger event preserving the Phase B finding.

---

## 5. Authority model (`DEC-007`)

The human operator owns intent, priority, scope, authorization, acceptance, and irreversible actions.

Labels:
- `OPERATOR_AUTHORIZED`: backed by an explicit operator declaration (`operator_declaration_ref`, `authorized_operations`, `scope`).
- `TECHNICAL_ADJUDICATION`: evidence-based model verdict inside agreed criteria.
- `PROPOSAL` / `RECOMMENDATION`: suggested action, not authorized for execution.
- `ACCEPTED_BY_OPERATOR`: explicit human acceptance observed.
- `NOT_AUTHORIZED`: must not be executed.

**Non-self-authorization:** agents cannot promote their own proposal or a `CONSOLIDATOR` ruling into `OPERATOR_AUTHORIZED`. Structural checks cannot authenticate human identity.

---

## 6. Single-writer rule & scope control

- Exactly one writer owns the objective branch at a time. All other agents remain read-only.
- Transferring ownership requires `writer_ownership.transfer_requested: true` and `previous_writer_stopped: true`.
- On a shared branch with another active workstream working on disjoint files, the writer must verify `git status --short` before and after work, restrict staging strictly to its allowed paths, and never run `git add -A`, `git reset`, `git checkout`, `git stash`, or `git clean`.

---

## 7. Findings, severity, and identity (`DEC-004`)

Severities:
- **`BLOCKER`:** prevents safe/correct completion (data loss, security breach, broken invariant, failed acceptance criterion).
- **`MATERIAL`:** substantial correctness, compatibility, maintainability, or assurance defect requiring disposition before acceptance.
- **`MINOR`:** bounded non-blocking issue; record for later.
- **`NIT`:** style or preference; never blocks.

Identity rules:
- `finding.id` (`AUD-NNN`) is immutable and never reused for a different defect.
- Material `claim` changes create a **new** `AUD-NNN` with `linked_from` referencing the prior finding.
- Severity changes require an explicit `finding_reclassified` ledger event preserving the original severity, actor, serial, and rationale.

---

## 8. Evidence quality, proportional audit & validation cadence

- Prefer reproducible primary evidence: full 40-hex SHAs, exact paths/lines, executed commands, and actual outputs.
- Clearly distinguish observed facts, inferences, technical adjudications, and recommendations.
- Never claim tests, commits, pushes, merges, or remote CI unless actually executed and observed.
- **Proportional audit & convergence:** keep audits proportional to risk and scope. Do not convert known, documented limitations into new correction rounds without demonstrated materiality. **One consolidated corrective round** is the standard; trigger another only for a newly discovered critical/material defect or demonstrable regression.
- **Objective closure:** close when no known critical/material defect remains in scope — not abstract perfection or properties outside the tools' verifiable reach.
- Follow project validation cadence: run full relevant suites at the end of a coherent unit; skip code suites for documentation-only changes unless executable artifacts/examples are affected.

---

## 9. Completion, recovery, and truncation

- Every `4.0.1` envelope ends with `end` as the final direct key inside its `bilateral_*` envelope root mapping (`DEC-009`) and uses only canonical `end.status` values defined in `references/output-contract.md` §1 (`IN_PROGRESS`, `AWAITING_OPERATOR`, `RECOVERY_REQUIRED`, `CLOSED`). Only `CLOSED` ends a cycle; `IN_PROGRESS` marks an intermediate complete envelope.
- Termination failures **MUST** be diagnosed distinctly as `TRUNCATED`, `MISSING_END_KEY`, or `MALFORMED_YAML` (per `references/output-contract.md` §1). None may be accepted or executed as complete. The recipient preserves the partial raw payload and historical record, halts with `end.status: RECOVERY_REQUIRED`, and requests explicit recovery/retransmission under a new serial; a continuation must never retroactively validate truncated content.
- If a cycle cannot proceed due to divergence, missing authorization, or concurrent writer, emit `end.status: AWAITING_OPERATOR` with exact factual evidence and minimal reversible recovery options.
- Read-only handling of legacy `2.x` envelopes follows `references/output-contract.md` §9 (`DEC-006`).
