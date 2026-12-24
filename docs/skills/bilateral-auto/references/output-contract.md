# BILATERAL AUTO — Output Contract & Schema SSOT (`4.0.1`)

> **Authority:** This document is the **sole normative source of truth (SSOT)** for all `BILATERAL 4.0.1` YAML schemas, validation levels, canonical ledger compaction, and `2.x` legacy read compatibility. All other docs, templates, examples, and validators must conform to this specification.

---

## 1. Envelope roots and `end` terminator (`DEC-008`, `DEC-009`)

Role-specific roots specialize the conceptual envelope:
- `GIVER` → `bilateral_handoff`
- `TAKER` → `bilateral_return`
- `REEVALUATOR` → `bilateral_audit`
- `CONSOLIDATOR` → `bilateral_adjudication`

**Envelope boundary (`U2-AUD-001`):** the object keyed by `bilateral_handoff`, `bilateral_return`, `bilateral_audit`, or `bilateral_adjudication` is the **envelope root mapping**. The `end` key belongs **inside that envelope root mapping** — not on the outer YAML mapping that identifies the message type.

Every `4.0.1` envelope **MUST** declare `end` as the **final direct key inside the envelope root mapping** (no sibling key may follow `end` inside that mapping, and `end` must not be nested deeper inside another field or placed outside `bilateral_*`):
- **Dual verification rule (`DEC-009`):** validators must check `end` both:
  1. **Lexically on the raw envelope text:** identify the single envelope root mapping (`bilateral_handoff`, `bilateral_return`, `bilateral_audit`, or `bilateral_adjudication`), walk its direct child keys in source order at the envelope's own indentation level (after stripping trailing whitespace/comments), and confirm that `end` is the last direct key (no subsequent sibling key or truncated trailing line).
  2. **Structurally after YAML parsing:** confirm `end` is a direct key of the parsed `bilateral_*` envelope mapping (not absent, not nested inside another field, and not placed on the outer YAML mapping), and is a mapping containing `status` (from the canonical enum below) and `complete: true` (or `false` when explicitly emitting a partial/diagnostic message).

YAML dict order alone is insufficient if duplicate keys or unparsed trailing bytes exist.

### Canonical `end.status` enum (`CORR-U1-002`)

This table is the **sole authoritative definition** of valid `end.status` values:

| `end.status` | Terminal? | Meaning |
| :--- | :---: | :--- |
| `IN_PROGRESS` | No | Intermediate complete message handing off work within an active cycle (`GIVER → TAKER`, `TAKER → REEVALUATOR`, `REEVALUATOR → CONSOLIDATOR`, etc.). **Never implies cycle closure.** |
| `AWAITING_OPERATOR` | No | Explicit halt waiting for human operator decision, authorization, or conflict resolution — including **stream divergence, lost serial, or ambiguous sequence**. **Not closed.** |
| `RECOVERY_REQUIRED` | No | Diagnostic halt emitted for recovery of a message whose content or structure cannot be accepted as a completed envelope (`TRUNCATED`, `MISSING_END_KEY`, or `MALFORMED_YAML`). **Not closed.** *(Operational stream-divergence decisions use `AWAITING_OPERATOR`, not `RECOVERY_REQUIRED`.)* |
| `CLOSED` | Yes | Cycle formally closed by `CONSOLIDATOR` once acceptance criteria and material findings are dispositioned. |

`end.complete: true` indicates only that **this envelope** is structurally finished; it **never** substitutes for `end.status: CLOSED`.

### Termination failure diagnostics (`DEC-009`, `CORR-U1-003`)

Validators and receivers **MUST** distinguish these three non-equivalent failure conditions:

| Diagnostic code | Condition | Accepted as complete? |
| :--- | :--- | :---: |
| `TRUNCATED` | Stream interrupted before envelope completion (e.g., cut-off mid-line, EOF before terminator, or incomplete trailing block). | No |
| `MISSING_END_KEY` | YAML parses syntactically as a mapping containing the envelope root (`bilateral_*`), but `end` is absent as a direct key of that envelope mapping, is nested inside another field, is placed on the outer YAML mapping, or is not the final direct key in source order. | No |
| `MALFORMED_YAML` | Syntactic error prevents YAML parsing (e.g., broken indentation, unclosed quotes, invalid token). | No |

**Binding recovery rules:**
- The three diagnostics **MUST NOT** be collapsed into a generic error or treated as equivalent.
- None of the three may be accepted as a completed envelope or executed.
- Recovery **MUST** preserve the partial raw payload and historical record intact.
- A subsequent continuation envelope **MUST NOT** retroactively validate a failed envelope (`TRUNCATED`, `MISSING_END_KEY`, or `MALFORMED_YAML`) without explicitly recording the recovery (new serial referencing the failed message).

---

## 2. Core identity & writer ownership

```yaml
stream_id: "<lowercase-slug>"         # DEC-001: required, operator-allocated, stable & unique per stream
serial: "BILAT-YYYYMMDD-NNN"          # DEC-001: monotonic NNN within stream_id
protocol: "BILATERAL 4.0.1"           # exact normative version for new messages
profile: "LIGHT | STANDARD | CRITICAL"
mode: "AUTO | EXPLICIT"
role: "GIVER | TAKER | REEVALUATOR | CONSOLIDATOR"
direction: "<ROLE_A> -> <ROLE_B>"
sender: "<AGENT_ID>"
recipient: "<AGENT_ID>"
in_response_to: "BILAT-YYYYMMDD-NNN | null"   # null ONLY on stream bootstrap
status: "<ROLE_SPECIFIC_STATUS>"
writer_ownership:
  current_writer: "<AGENT_ID | NONE>"
  transfer_requested: true | false
  previous_writer_stopped: true | false | "NOT_APPLICABLE"
```

### `stream_id` format & identity rules (`DEC-001`, `CORR-U1-001`)

- **Type & format:** mandatory non-empty string matching `^[a-z0-9][a-z0-9._-]{2,63}$` (3–64 lowercase ASCII characters, digits, `.`, `_`, or `-`).
- **Message identity key:** the unique identity of every `4.0.1` message is `(stream_id, serial)`.
- **Serial scope:** `serial` monotonicity and non-reuse are scoped strictly **within** its `stream_id`. Independent streams may maintain independent serial sequences without collision.
- **Allocation authority:** only the human operator allocates `stream_id`. Agents **MUST NOT** silently create a new `stream_id` to bypass a serial collision.
- **Continuity:** continuing an existing collaboration preserves its `stream_id`; starting a new independent collaboration receives a new `stream_id`.
- **Date metadata:** `YYYYMMDD` in `serial` remains temporal metadata only and is neither an ordering mechanism nor part of `stream_id`.

---

## 3. Typed `repository`, `target`, and `worktree_state` (`DEC-004`, `DEC-005`, `DEC-008`)

`worktree_state` is **always** a typed object — free-form strings are forbidden in `4.0.1`.

```yaml
worktree_state_schema:
  status: "CLEAN | DIRTY | NOT_CHECKED"
  staged: []                          # repo-relative paths from git diff --cached --name-only
  unstaged: []                        # repo-relative paths from git diff --name-only
  untracked: []                       # repo-relative paths from git ls-files --others --exclude-standard
  preexisting_wip_preserved: true | false | "NOT_APPLICABLE"
```

**Explicit integrity limit (`DEC-005`):** Comparing `staged`, `unstaged`, and `untracked` path lists detects disappearance, unauthorized additions, and undeclared moves across index/worktree/untracked sets. Path lists alone **do not prove byte-for-byte content integrity**; byte integrity requires an explicit content hash or diff digest (Level 4 external verification).

```yaml
repository:
  name: "owner/repository"
  branch: "<branch-name>"
  base_sha: "<40-hex | UNKNOWN>"
  head_sha: "<40-hex | UNKNOWN>"
  head_changed: true | false          # if true, head_change_reason is mandatory
  head_change_reason: "<string | null>"
  upstream: "<remote/branch | UPSTREAM_NOT_CONFIGURED>"
  ahead_behind: "<ahead>/<behind> | NOT_CHECKED"
  worktree_state: <worktree_state_schema>

target:                               # mandatory for REEVALUATOR and CRITICAL
  repository: "owner/repository"
  branch: "<branch-name>"
  base_sha: "<40-hex>"                # UNKNOWN forbidden when asserting audit completion
  head_sha: "<40-hex>"                # UNKNOWN forbidden when asserting audit completion
  diff_scope: []                      # repo-relative paths covered by the immutable diff
  worktree_state: <worktree_state_schema>
  blind_first_pass:
    required: true | false
    stage: "INITIAL_BLIND | POST_DISCLOSURE | NOT_APPLICABLE"
    rationale_withheld_until_verdict: true | false
```

### Contextual constraints for `UNKNOWN` SHAs (`DEC-008`)

- `base_sha: "UNKNOWN"` / `head_sha: "UNKNOWN"` are **permitted only** during bootstrap, discovery before Git inspection, or when Git is explicitly reported unavailable (with reason).
- `UNKNOWN` is **forbidden** in:
  - `target` of a completed `REEVALUATOR` audit (`status: AUDIT_COMPLETE`);
  - `TAKER` returns claiming a verified commit or push;
  - `CONSOLIDATOR` adjudications closing a `STANDARD` or `CRITICAL` cycle (`end.status: CLOSED`).

---

## 4. Operator authorization (`DEC-007`)

`authorization` is unified across all four roles (replaces the standalone `authorization_required` field from `2.5.1`).

```yaml
authorization:
  status: "OPERATOR_AUTHORIZED | NOT_AUTHORIZED | NOT_REQUIRED"
  required_for_next_action: true | false
  operator_declaration_ref: "<exact message/serial/quote reference | null>"
  authorized_operations: []           # explicit list (e.g. ["edit_allowed_paths"])
  gated_operations: []                # require separate operator authorization
  scope: []                           # allowed repo-relative paths
  prohibited: []
```

**Binding rules (`DEC-007`):**
1. When `status: "OPERATOR_AUTHORIZED"`, `operator_declaration_ref`, `authorized_operations`, and `scope` **MUST** be non-empty.
2. Agents **cannot self-authorize**; a model's recommendation, prior `AUTO` mode, or `CONSOLIDATOR` adjudication never satisfies `OPERATOR_AUTHORIZED`.
3. **Epistemic limit:** structural validators check that `operator_declaration_ref` is present and well-formed, but **cannot authenticate** that a human operator actually issued it.

---

## 5. Collections: `findings` and `rulings` (`DEC-004`, `DEC-008`)

Both `findings` and `rulings` are **always YAML lists** (collections; use `[]` when empty — never omit or replace with a single object).

```yaml
findings:
  - id: "AUD-NNN"                     # immutable, never reused across distinct defects
    linked_from: "<AUD-NNN | null>"   # set when replacing a finding after material claim change
    severity: "BLOCKER | MATERIAL | MINOR | NIT"
    classification: "CONFIRMED_DEFECT | MATERIAL_RISK | MISSING_EVIDENCE | IMPROVEMENT | STYLE"
    claim: "<verifiable technical claim>"
    evidence: "<exact path/line/command/output>"
    impact: "<concrete impact>"
    status: "OPEN | RESOLVED | ACCEPTED_RESIDUAL | DEFERRED | REJECTED"
    authored_by: "<AGENT_ID>"
    implemented_by: "<AGENT_ID | null>"
    verified_by: "<AGENT_ID | null>"

rulings:
  - id: "DEC-NNN"                     # immutable
    authority: "OPERATOR_AUTHORIZED | TECHNICAL_ADJUDICATION | PROPOSAL | RECOMMENDATION"
    subject: "<decision topic>"
    decision: "APPROVED | CONDITIONALLY_APPROVED | REJECTED | DEFERRED | NEEDS_OPERATOR"
    rationale: "<evidence-based rationale>"
    linked_findings: []               # list of AUD-NNN IDs
```

### Finding identity rule (`DEC-004` / `AUD-001`)

- A `finding.id` is **immutable and never reused** for a different defect.
- Comparing a finding across envelopes uses strict failure on **either** field (`claim` **OR** `severity`), never `AND`.
- **Material `claim` change:** creates a **new** `finding.id` with `linked_from: <old_id>`; the original record remains preserved in history.
- **Severity reclassification:** requires an explicit `finding_reclassified` ledger event carrying `from_severity`, `to_severity`, `actor`, `serial`, and `reason`. Preserves the original record.

---

## 6. Append-only `ledger` & reproducible compaction (`DEC-003`)

### Event-specific entry schemas (`DEC-008`)

Each entry in `ledger.entries` has a common envelope (`entry_id`, `seq`, `event_type`, `actor`, `serial`, `reason`) plus `event_type`-specific required fields:

| `event_type` | Required payload fields |
| :--- | :--- |
| `finding_opened` | `ref_id` (`AUD-NNN`), `severity`, `claim` |
| `finding_status_changed` | `ref_id` (`AUD-NNN`), `from_status`, `to_status` |
| `finding_reclassified` | `ref_id` (`AUD-NNN`), `from_severity`, `to_severity` |
| `finding_linked` | `ref_id` (new `AUD-NNN`), `linked_from` (old `AUD-NNN`) |
| `ruling_recorded` | `ref_id` (`DEC-NNN`), `authority`, `decision` |
| `writer_transferred` | `from_writer`, `to_writer`, `previous_writer_stopped` |
| `head_updated` | `from_head_sha`, `to_head_sha` |
| `serial_gap_declared` | `expected_serial`, `actual_serial` |

```yaml
ledger:
  entries_count: 0                    # cumulative total including compacted segments
  compacted_segments:                 # immutable historical summaries (never replace active OPEN items)
    - segment_id: "SEG-001"
      first_entry_id: "LED-001"
      last_entry_id: "LED-020"
      entry_count: 20
      canonical_format: "json-utf8-sortkeys-compact-v1"
      digest_sha256: "<64-hex>"
  entries: []                         # active append-only entries (includes ALL entries for OPEN findings)
```

### Canonical serialization & reproducible `SHA-256` (`DEC-003`)

- **Canonical input format (`json-utf8-sortkeys-compact-v1`):** serialize the ordered list of compacted entry objects as UTF-8 JSON with:
  - keys sorted lexicographically (`sort_keys=True`),
  - minimal separators (`separators=(",", ":")`),
  - non-ASCII preserved (`ensure_ascii=False`),
  - no trailing newline.
- **Digest:** lowercase hexadecimal `SHA-256` of those exact UTF-8 bytes.
- **Rule:** a stored `digest_sha256` without access to its canonical segment input is **structurally valid but cryptographically unverified** — validators must report that distinction explicitly rather than claiming verified integrity.
- **Compaction boundary:** only entries belonging exclusively to terminal items (`RESOLVED`, `ACCEPTED_RESIDUAL`, `DEFERRED`, `REJECTED` rulings/findings) may be moved into a compacted segment. Every `OPEN` finding and its latest state/reclassification history **MUST** remain in `ledger.entries`.

---

## 7. Profile & role field requirements (`DEC-008`)

| Requirement | `LIGHT` | `STANDARD` | `CRITICAL` |
| :--- | :---: | :---: | :---: |
| Core header + `end` terminator | Mandatory | Mandatory | Mandatory |
| `repository` with typed `worktree_state` | Mandatory | Mandatory | Mandatory |
| `authorization` object | Mandatory | Mandatory | Mandatory |
| `target` (for `REEVALUATOR`) | Recommended | Mandatory | Mandatory (no `UNKNOWN` SHAs) |
| `blind_first_pass` sequential disclosure | Optional | Recommended | **Mandatory** |
| `findings` / `rulings` lists | Mandatory (`[]` ok) | Mandatory | Mandatory |
| `ledger` append-only | Optional | Mandatory | **Mandatory** (`implemented_by != verified_by` for `BLOCKER`/`MATERIAL`) |

---

## 8. Four validation levels (`AUD-006`)

1. **Level 1 — Structural:** YAML syntax, required keys per role/profile, field types, `UNKNOWN` SHA constraints, `end` lexical + structural check.
2. **Level 2 — Pairwise:** matching `stream_id`, `in_response_to` match, monotonic `NNN` within `stream_id` (including date rollover), allowed role transition, explicit writer transfer, WIP delta across `staged` + `unstaged` + `untracked`, `head_change_reason` when HEAD changed, strict finding identity (`OR` mismatch rule).
3. **Level 3 — Historical Chain / Ledger:** unique immutable IDs, valid state transitions, `implemented_by != verified_by` in `CRITICAL`, compaction boundary rules, and `digest_sha256` verification when canonical segment input is available.
4. **Level 4 — External Factual Verification:** real Git inspection, diff reading, test execution, hash checks, and human operator authentication. **Out of scope for automated envelope validators.**

---

## 9. Legacy `2.x` read compatibility (`DEC-006`)

- New messages **MUST** emit `protocol: "BILATERAL 4.0.1"`.
- Readers/validators accepting `protocol: "BILATERAL 2.5.0"` or `"BILATERAL 2.5.1"` MUST switch to a **version-specific legacy parser mode** (`legacy_read_only: true`):
  - Do **NOT** require `4.0.1`-only fields (`stream_id`, `profile`, `writer_ownership`, typed `worktree_state` object, `ledger`, `end` terminator, `authorization.operator_declaration_ref`).
  - Map `2.5.1`'s `next_action.authorization_required` to an advisory compatibility note without rewriting the original message.
  - Report explicitly in validation output which `4.0.1` checks were **skipped due to `2.x` legacy schema** (`skipped_checks[]`). Never silently pass them as verified.
