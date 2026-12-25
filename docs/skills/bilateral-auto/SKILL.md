# BILATERAL AUTO — Skill 2.5.1

## Purpose

Run controlled, evidence-based, serial collaboration between AI agents (especially ChatGPT and Gemini) on one repository and one active objective. The protocol minimizes Git complexity, protects operator work, separates execution from independent audit, and makes every handoff reproducible.

## Mandatory initialization

Before any repository action:
1. Read this file and the applicable references/templates in this skill.
2. Read repository instructions (for example `AGENTS.md`, `GEMINI.md`) and relevant project state.
3. Identify the repository, active branch, objective, current role, authorization, and latest bilateral serial.
4. Establish Git state using the synchronization contract in `references/git-collaboration-model.md`.
5. If required context, authorization, or evidence is missing, ask one focused question and HALT. Do not infer permission from protocol mode.

## Operating model

- One active objective per cycle; one development branch for that objective.
- One writer at a time. Agents work serially: executor writes, independent auditor reads; ownership changes only through an explicit handoff.
- `main` is the consolidated, known-good line. A feature branch is merged when its objective is accepted; the next objective gets its own branch.
- Parallel feature branches, worktrees, forks, and pull requests are not defaults. Use them only when a concrete technical need exists or the operator explicitly requests them.
- A shared branch does not authorize simultaneous writes. Before taking write ownership, synchronize and confirm the prior writer has stopped.
- Preserve all tracked modifications, staged changes, untracked files, and user-created artifacts.

## Authority and roles

The human operator owns intent, priority, scope, authorization, and acceptance. Model judgment is not operator authorization.

Roles are functional and may rotate:
- **GIVER:** packages a bounded task and evidence for another agent.
- **TAKER:** receives the task, confirms scope/authority, executes or investigates, and returns evidence.
- **REEVALUATOR:** independently reassesses a prior result or disputed conclusion.
- **CONSOLIDATOR:** reconciles evidence and produces the accepted state/handoff.

At any point identify exactly one writer. An auditor is read-only against the audited target. The auditor reports findings; it does not silently repair them.

## Modes

- **AUTO:** follow the protocol's prescribed role transitions and stop conditions. AUTO does not grant extra repository permissions.
- **EXPLICIT:** perform only the action expressly requested by the operator. Missing authorization means HALT.
- A clear operator instruction can authorize a bounded write operation. Destructive, history-rewriting, publication, merge, release, and deployment actions require explicit action-specific authorization.

## Serial and message contract

Use `BILAT-YYYYMMDD-NNN`. Keep the sequence continuous within the collaboration stream; do not reset it when changing roles or topics. Preserve the exact serial in `in_response_to`. Each message declares protocol version, mode, direction, sender, recipient, status, repository/branch context, and evidence. `sender` is mandatory in every role-specific envelope.

Use the templates in `templates/`. Handoffs must be executable by the recipient without reconstructing hidden context. Returns must report what was actually done, what was not done, and evidence. Never claim success based on intention.

## Required synchronization

Follow `references/git-collaboration-model.md`. At minimum inspect:
```bash
git status --short
git branch --show-current
git rev-parse HEAD
git remote -v
git fetch origin
git status -sb
```
Compare repository identity, branch, full commit SHA, upstream, ahead/behind, staged/unstaged changes, and untracked paths. If upstream is absent, inspect the exact remote branch with `git ls-remote --heads origin <branch>`; do not silently configure upstream. A matching HEAD does not prove working-tree synchronization.

## Write and safety rules

1. Inspect every destination path before writing.
2. Never overwrite, delete, move, stage, or discard user work merely to make synchronization easier.
3. Stop on unexplained divergence, path collision, concurrent writer, or ambiguous authority.
4. Fetch is read-only with respect to the working tree. Pull integrates and needs authorization plus WIP reconciliation.
5. Treat commit, push, merge, rebase, reset, clean, stash, force-push, tag, release, and deploy as gated operations. Require explicit authorization for the specific operation.
6. Prefer the smallest reversible operation. Do not invent branches, worktrees, PRs, or workflow complexity.
7. Keep project-specific rules in project governance files; this skill governs collaboration mechanics, not product architecture.

## Execution and audit

The executor records the exact base commit, files in scope, changes, commands, and results. The auditor inspects the same immutable commit/diff and checks only material correctness, safety, requirements, and regressions. Findings must identify evidence, impact, severity, and a concrete disposition. Separate:
- confirmed defect;
- material risk / missing evidence;
- non-blocking improvement;
- stylistic preference.

Do not turn marginal preferences into blockers or reopen accepted decisions without new material evidence. Tests should follow project policy and be run at the end of a coherent implementation unit; documentation-only work does not require code suites unless executable artifacts are affected.

## Completion

A cycle is complete only when the operator's acceptance criteria are met, applicable checks have been run, material findings are resolved or explicitly accepted, and the return reports:
- repository and branch;
- base and final full HEAD;
- upstream and ahead/behind (or why unavailable);
- working-tree state, including untracked files;
- exact files/commits changed;
- checks run and outcomes;
- unresolved risks and deferred items;
- next action and its authorization status.

Never describe a repository as fully synchronized when only refs or HEAD were compared. Never claim tests, commits, pushes, merges, or deployments that were not verified.
