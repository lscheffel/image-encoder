# Changelog

## 2.5.0 — 2026-12-23

### Added
- Human-operator / multi-agent control plane: operator authority, agent independence, serial handoff boundaries, and single-writer discipline.
- Normative `software-git-linear` profile for individual/LLM-assisted development: one objective, one active branch, one shared checkout, sequential agent turns, and no worktree/PR/fork by default.
- Explicit synchronization model separating worktree, index, local commits, remote-tracking refs, remote refs, and other workspaces.
- Objective lifecycle, checkpoint/commit policy, risk-based validation, integration gates, recovery rules, and return checklist.
- Stop-and-reconcile rules for branch/HEAD/upstream/worktree drift and untracked WIP.

### Changed
- Reworked the base skill as a human-governed multi-agent control plane, not merely model-to-model exchange.
- Made serial execution and one active writer the default for shared workspaces; parallelism requires an isolation/integration rationale.
- Replaced ambiguous Git branching guidance with a linear default and explicit exceptions.
- Expanded role templates and examples for real software missions.
- Clarified that fetch, pull, checkout, merge, rebase, commit, push, tag, release, and deploy are distinct operations.
- Clarified that matching HEAD proves commit identity only, not a clean worktree or full synchronization.

### Audited and retained
- Mandatory initialization HALT; AUTO/EXPLICIT remain independent from the four operational roles.
- Pair-agnostic core with configurable exchange profiles; ChatGPT↔Gemini routing remains profile-specific.
- Flexible role transitions; no compulsory disagreement, consensus, or consolidation.
- Epistemic labels, granular authorization, WIP preservation, evidence provenance, and receiver-side adjudication.

### Compatibility
2.5.0 remains backward-readable with 2.4.0 artifacts. New artifacts should declare 2.5.0. Never renumber historical serials or silently rewrite prior decisions. The software Git profile is a default, not a constraint against explicit operator choice.
