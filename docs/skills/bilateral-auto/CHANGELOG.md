# Changelog

## 2.4.0 — 2026-12-23

### Added
- Pair-agnostic exchange profiles with a normative ChatGPT↔Gemini reference profile.
- Correlated `bilateral_return` envelope, sender/recipient/direction routing, and `in_response_to`.
- Continuous serial policy and configurable sender allocation; odd/even allocation is limited to the current ChatGPT↔Gemini profile.
- Explicit distinction between mission handoffs and correlated returns, plus return adjudication requirements.
- Git-aware workflow for repository tasks: pre-modification state inspection, WIP preservation, fetch/integration distinction, and granular commit/push/merge authorization.
- Granular authorization categories, evidence provenance, stop conditions, and repository-state reporting.
- Generic handoff/return schemas and illustrative end-to-end exchange examples.

### Changed
- Updated normative metadata and role templates to schema 2.0 / protocol 2.4.0.
- Clarified Git requirements are conditional and do not apply to unrelated work.
- Tightened context portability: recipients must verify access and cannot assume shared memory, files, tools, or execution environments.
- Clarified that a return is not self-approving and must be adjudicated by the receiving model.

### Preserved from 2.3.0
- Mandatory initialization HALT.
- AUTO/EXPLICIT as role-resolution modes, independent from exactly four operational roles.
- Flexible entry at any stage, non-linear transitions, optional consolidation, and no compulsory consensus.
- Explicit authorization boundaries and prohibition on inventing evidence or decisions.

### Compatibility
Major protocol revision. Existing 2.3.0 artifacts remain interpretable, but new handoffs should use schema 2.0 and protocol 2.4.0. Profiles may define migration rules for legacy serials/envelopes; never silently renumber historical exchanges.
