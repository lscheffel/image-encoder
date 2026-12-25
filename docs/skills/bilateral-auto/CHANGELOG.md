# Changelog — BILATERAL AUTO

## 4.0.1 — 2026-12-24 *(Unidade 1: Normativo e SSOT — em adjudicação)*

### Added
- Canonical YAML frontmatter in versioned `SKILL.md` (`version: 4.0.1`).
- Operational profiles: `LIGHT`, `STANDARD` (default), and `CRITICAL`.
- `references/relay-flow.md` defining allowed role transitions, sequential *blind first pass* disclosure (`DEC-002`), writer ownership transfer, truncation/recovery, and explicit closure.
- Sole schema authority (SSOT) in `references/output-contract.md` with typed `worktree_state` (`staged`, `unstaged`, `untracked`, `preexisting_wip_preserved`), contextual `UNKNOWN` SHA constraints, unified `authorization` (referencing explicit operator declaration), `findings`/`rulings` collections, event-specific append-only `ledger` schemas, canonical JSON `SHA-256` compaction (`json-utf8-sortkeys-compact-v1`), dual lexical+parsed `end` terminator check, and four explicit validation levels (1–4).
- Operator-allocated `stream_id` and composite message identity `(stream_id, serial)` with strictly monotonic `NNN` per stream across date rollovers and declared gap events (`DEC-001`).
- Version-specific read-only compatibility rules for legacy `2.x` envelopes (`DEC-006`).

### Changed
- Aligned `references/protocol-specification.md` and `references/git-collaboration-model.md` to reference `references/output-contract.md` as SSOT without weakening any `2.5.1` safeguard.
- Documented explicitly that path lists alone do not prove byte integrity (`DEC-005`) and that structural validation does not authenticate human identity (`DEC-007`).
- Applied post-audit SSOT corrections (`BILAT-20261224-061`):
  - `CORR-U1-001`: added mandatory operator-allocated `stream_id` (`^[a-z0-9][a-z0-9._-]{2,63}$`) with `(stream_id, serial)` message identity across `output-contract.md`, `protocol-specification.md`, `relay-flow.md`, and `SKILL.md` (excluded from `2.x` legacy requirements).
  - `CORR-U1-002`: declared canonical `end.status` enum (`IN_PROGRESS`, `AWAITING_OPERATOR`, `RECOVERY_REQUIRED`, `CLOSED`) solely in `output-contract.md` §1 and aligned all references.
  - `CORR-U1-003`: added distinct termination-failure diagnostics (`TRUNCATED`, `MISSING_END_KEY`, `MALFORMED_YAML`) with non-equivalence, raw partial payload preservation, and no retroactive validation without recorded recovery.
- Applied final minor normative alignment (`BILAT-20261224-063`):
  - `DEC-FINAL-001` / `DEC-FINAL-002`: separated `AWAITING_OPERATOR` (stream divergence, lost serial, ambiguous sequence) from `RECOVERY_REQUIRED` (messages failing completion as `TRUNCATED`, `MISSING_END_KEY`, or `MALFORMED_YAML`).
  - `DEC-FINAL-003`: updated `CHANGELOG.md` entry from legacy single-stream phrasing to `(stream_id, serial)` multi-stream allocation.
  - `DEC-FINAL-004`: generalized the non-retroactive recovery rule in `output-contract.md` to cover all three termination-failure diagnostics.
- Applied envelope-boundary correction (`BILAT-20261224-066` / `U2-AUD-001`):
  - Clarified in `output-contract.md` §1 (and aligned `SKILL.md`, `protocol-specification.md`, and `relay-flow.md`) that `bilateral_handoff` / `bilateral_return` / `bilateral_audit` / `bilateral_adjudication` is the envelope root mapping, and `end` must be the **final direct key inside that envelope root mapping** — not on the outer YAML mapping. The 6 Unit 2 artifacts (`templates/` and `examples/`) already conform and remained untouched.
- Applied Unit 4 operational workflow optimization (`BILAT-20261224-093`):
  - Documented the canonical capability-based flow (`investigate → solve → delegate → execute → audit → consolidate`) across `SKILL.md`, `protocol-specification.md`, `relay-flow.md`, and all four role templates without altering `output-contract.md`, `scripts/`, or `tests/`.
  - Added explicit rules against rediscovering adjudicated decisions without material contrary evidence, for risk-proportional audits, for one consolidated corrective round as standard, and for objective scope-bounded closure.

### Preserved
- One objective, one branch, one writer at a time, read-only auditor, immutable audit target, multidimensional Git state, WIP/collision preservation, explicit authorization gates, and `GIVER`/`TAKER`/`REEVALUATOR`/`CONSOLIDATOR` roles.

### Pending (not part of Unit 1)
- Unit 2: `templates/` and `examples/` projections.
- Unit 3: `scripts/validate_envelope.py` and `tests/test_validate_envelope.py`.
- Optional synchronization of the global skill installation (requires separate explicit authorization).

---

## 2.5.1 — 2026-12-23

### Fixed
- Added the mandatory `sender` field to all role templates and both examples.
- Clarified that `bilateral_message` in the output contract is a conceptual envelope specialized by role-specific templates; role-specific fields may differ while mandatory identity fields remain required.
- Made `authorization_required` in the TAKER return template explicitly variable (`true | false`).

## 2.5.0 — 2026-12-23

### Added
- Formal serial collaboration model: one active objective, one objective branch, one writer at a time.
- Explicit separation of operator authority, executor responsibility, auditor responsibility, and adjudication.
- Full Git synchronization contract covering repository identity, branch, full HEAD, upstream, divergence, index, working tree, and untracked files.
- Explicit authorization gates for integration, history rewriting, publication, and release operations.
- Collision/WIP preservation and stop/recovery procedures.
- Evidence-based audit severity and completion reporting.

### Changed
- Removed ambiguity that could encourage unnecessary parallel branches, worktrees, forks, or PRs.
- Clarified that AUTO mode does not expand permissions.
- Clarified that matching HEAD or successful fetch does not establish full synchronization.
- Aligned validation cadence with coherent implementation units and project governance.

### Preserved
- GIVER, TAKER, REEVALUATOR, and CONSOLIDATOR roles.
- AUTO and EXPLICIT modes.
- Continuous bilateral serials and handoff/return semantics.

## 2.4.0
- Pair-agnostic bilateral protocol with role templates, modes, serials, and output contract.
