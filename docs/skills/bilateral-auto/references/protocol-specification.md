# BILATERAL AUTO — Protocol Specification 2.5.0

## 1. Message envelope

Every protocol message declares:
- serial;
- protocol version;
- mode;
- direction;
- sender and recipient;
- role;
- status;
- response correlation (`in_response_to`);
- repository, branch, base/head, and relevant Git evidence;
- bounded objective and authorization;
- actions performed/not performed;
- evidence, findings, risks, and next action.

Use YAML for machine-readable handoffs/returns. Do not omit unknown fields silently; use explicit values such as `NOT_CHECKED`, `NOT_CONFIGURED`, or `NOT_APPLICABLE`.

## 2. Serial discipline

Format: `BILAT-YYYYMMDD-NNN`. Serials are continuous within the bilateral stream, including across role changes and version changes. Preserve exact serial correlation. Do not fabricate a serial or reset numbering because a chat changed.

For a two-agent stream, the established convention may assign odd/even numbers to agents; this is a stream convention, not a security or authority boundary. The envelope must always identify sender and recipient explicitly.

## 3. Modes

### AUTO
The agent follows mandatory initialization, role behavior, evidence collection, safety gates, and prescribed next transition. AUTO does not grant permission for an operation that otherwise requires operator authorization.

### EXPLICIT
The agent performs only the expressly requested bounded task. It still obeys repository instructions, WIP protection, and safety gates.

## 4. Roles

### GIVER
Creates a complete, bounded handoff. States the intended result, context, scope, authorization, constraints, acceptance criteria, evidence required, and stop conditions.

### TAKER
Acknowledges the exact handoff, checks local/repository state, resolves no ambiguity by guessing, and performs only authorized work. Returns an auditable record.

### REEVALUATOR
Independently rechecks disputed or consequential conclusions against the cited evidence. Must disclose whether the evidence is complete and whether the target changed. Does not modify the target.

### CONSOLIDATOR
Combines accepted evidence, resolves contradictions transparently, records the final disposition, and creates the next handoff if needed. Does not convert a recommendation into operator approval.

## 5. Authority model

The operator is the authority for user intent, scope, priority, permissions, acceptance, and irreversible decisions.

The executor has delegated authority only for the specified task and operations. The auditor has read-only authority over the audit target. The consolidator adjudicates technical evidence within the agreed criteria, but cannot grant missing operator authorization.

Use these labels:
- `OPERATOR_AUTHORIZED`: explicit authorization is present.
- `TECHNICAL_ADJUDICATION`: evidence-based model conclusion.
- `PROPOSAL`: suggested action, not yet authorized.
- `RECOMMENDATION`: preferred option, not executed.
- `ACCEPTED_BY_OPERATOR`: operator acceptance explicitly observed.
- `NOT_AUTHORIZED`: action must not be performed.

## 6. Single-writer rule

Exactly one writer owns the objective branch at a time. All other agents are read-only. Transfer ownership through a handoff/return that identifies the last completed commit and confirms the prior writer has stopped. Sequential use of a shared branch is allowed; concurrent writes are not.

## 7. Scope and change control

Every task has:
- objective and non-goals;
- allowed paths/components;
- prohibited changes;
- acceptance criteria;
- validation requirements;
- stop conditions.

If scope must expand, present the reason and obtain operator authorization before proceeding. Do not include unrelated cleanup.

## 8. Evidence quality

Prefer reproducible primary evidence: exact commands, full commit IDs, file paths, hashes, test names/results, and source excerpts. Distinguish observed fact, inference, and recommendation. Cite only evidence actually inspected.

An assertion such as "synced", "clean", "tested", "committed", "pushed", or "merged" must be supported by a corresponding check/result.

## 9. Findings and severity

- **BLOCKER:** prevents safe/correct completion; data loss, security breach, broken invariant, or explicit acceptance criterion failure.
- **MATERIAL:** substantial correctness, maintainability, compatibility, or assurance risk; requires disposition before acceptance.
- **MINOR:** bounded non-blocking issue; record for later.
- **NIT:** style/preference; do not block.

Each finding includes evidence, impact, severity, and recommended disposition. Do not inflate severity to force a preferred design.

## 10. Validation cadence

Follow project governance. Run checks at the end of a coherent implementation unit. Targeted checks during implementation are appropriate for concrete diagnostics. Documentation-only changes generally do not require code test suites unless executable examples, generated output, or tooling are affected. Never bypass explicit CI, security, or branch-protection gates.

## 11. Completion and handoff

A return reports:
- exact task and status;
- repository, branch, base and head;
- upstream and divergence;
- worktree/index/untracked state;
- files and commits changed;
- commands/checks and results;
- findings and dispositions;
- remaining risks and deferred work;
- next owner/action and authorization.

A task is not complete merely because files were edited. A publication is not a merge. A commit is not a push. A fetched ref is not a clean worktree.
