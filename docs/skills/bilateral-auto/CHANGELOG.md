# Changelog — BILATERAL AUTO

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
