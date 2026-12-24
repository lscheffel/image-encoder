# Changelog

## 2.5.0 — 2026-12-23

### Architectural revision
- Reframed the protocol as operator-led collaboration among one human operator and one or more AI agents.
- Made operator authority, bounded delegation, write ownership, and portable context explicit.
- Added a normative Git collaboration workflow for sequential agents in a shared repository.
- Defined the default single-objective, single-active-branch, single-checkout, single-writer workflow.
- Explicitly removed worktrees, parallel branches, and pull requests as assumed/default requirements; they remain opt-in or repository-mandated.
- Added a precise fetch-versus-pull distinction, divergence handling, synchronization criteria, WIP preservation, and a reusable emergency synchronization check.
- Added an explicit agent-to-agent remote synchronization protocol and write-ownership release at handoff.

### Base skill and contract audit
- Rewrote the base SKILL.md to make initialization, normative references, operator authority, execution discipline, and closure internally consistent.
- Expanded the protocol specification with operator/agent boundaries, single-writer safety, trust boundaries, evidence rules, and proportional closure.
- Upgraded the output contract to schema 2.1 with a repository state capsule, explicit expected return, validation statuses, and distinct local/commit/push/merge/release outcomes.
- Updated all four role templates and both original examples to protocol 2.5.0/schema 2.1.
- Added a three-party example showing the operator relaying sequential LLM work without assuming shared memory or simultaneous writes.

### Audit findings addressed
- **Material:** Git preflight did not establish upstream SHA or ahead/behind state before writing.
- **Material:** multi-agent concurrency and write ownership were not normatively controlled.
- **Material:** the previous skill did not define the user's linear branch lifecycle or explain when worktrees/PRs were unnecessary.
- **Material:** fetch, pull, and integration were distinguished but no complete safe synchronization decision procedure existed.
- **Material:** dirty/untracked state and remote commits versus local WIP were insufficiently specified for handoffs.
- **Material:** no normative emergency sync procedure or full commit SHA synchronization criterion existed.
- **Material:** return contracts did not provide a full reusable Git state capsule or clearly separate local completion from push/merge/release.
- **Addressed:** added operator authority, trust boundaries for retrieved repository content, provenance, and explicit validation states.
- **Preserved:** four operational roles, AUTO/EXPLICIT separation, pair-agnostic core, ChatGPT↔Gemini routing profile, continuous serial policy, mandatory initialization HALT, explicit authorization, and optional CONSOLIDATOR.
- **Compatibility:** 2.4.0 artifacts remain historically interpretable. New formal artifacts use schema 2.1 and protocol 2.5.0. Do not retroactively renumber or rewrite historical exchanges.

## 2.4.0 — 2026-12-23

### Added
- Pair-agnostic exchange profiles with a normative ChatGPT↔Gemini reference profile.
- Correlated bilateral_return envelope, sender/recipient/direction routing, and in_response_to.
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
