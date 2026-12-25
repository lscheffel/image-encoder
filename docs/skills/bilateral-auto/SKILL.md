---
name: bilateral-auto
version: 4.0.1
description: Coordinates controlled, evidence-based, serial collaboration between AI models across GIVER, TAKER, REEVALUATOR, and CONSOLIDATOR roles in AUTO or EXPLICIT mode with typed schemas, blind first pass, append-only ledger, and multidimensional Git/WIP safety.
triggers:
  - bilateral-auto
  - bilateral-collaboration
  - giver-taker-reevaluator-consolidator
intent_aliases:
  - colaboracao bilateral
  - revisao bilateral
  - modelos bilaterais
scope: repository
initialization: HALT
default_mode: AUTO
default_profile: STANDARD
operational_roles:
  - GIVER
  - TAKER
  - REEVALUATOR
  - CONSOLIDATOR
output_format: markdown-yaml
---

# BILATERAL AUTO — Skill 4.0.1

## Purpose

Run controlled, evidence-based, serial collaboration between AI agents on one repository and one active objective per cycle. Version `4.0.1` preserves every operational safeguard from `2.5.1` and adds operational profiles (`LIGHT`, `STANDARD`, `CRITICAL`), sequential *blind first pass* isolation, decision gates, an append-only ledger with reproducible compaction, typed schemas, explicit truncation detection, and version-specific read compatibility with `2.x` envelopes.

## Normative precedence

1. `references/output-contract.md` — **sole schema authority (SSOT)**
2. `references/protocol-specification.md` — protocol rules, roles, serials, blind pass, and gates
3. `references/git-collaboration-model.md` — Git state, WIP/collision safety, and audit target
4. `references/relay-flow.md` — state transitions, disclosure order, writer handoff, and recovery
5. `SKILL.md` — entrypoint, initialization, and operational summary
6. `templates/` and `examples/` — non-authoritative projections of the SSOT

Do not redefine schemas outside `references/output-contract.md`.

## Mandatory initialization

Before any repository action:
1. Read this file and the applicable reference files.
2. Read repository governance instructions (for example `AGENTS.md`, `GEMINI.md`) and relevant project state.
3. Identify repository, active branch, objective, profile (`LIGHT | STANDARD | CRITICAL`), mode (`AUTO | EXPLICIT`), current role, authorization, and latest bilateral serial.
4. Establish multidimensional Git state using `references/git-collaboration-model.md`.
5. If required context, authorization, or evidence is missing, ask one focused question and **HALT**. Do not infer permission from mode or profile.

## Operating model (preserved from `2.5.1`, refined in Unit 4)

- One active objective per cycle; one objective branch at a time.
- **Canonical operational flow:** `investigate → solve → delegate → execute → audit → consolidate`.
- **Capability-based leadership (no fixed model hierarchy):** the agent with sufficient context, access, and capability investigates and formulates the solution *before* delegating. Delegate only work that requires another environment, tool, local execution, or independent audit.
- **One writer at a time.** Agents operate serially: executor writes, independent auditor reads. Ownership transfers only through an explicit handoff confirming the prior writer has stopped.
- **No unnecessary rediscovery:** `TAKER` does not rediscover or reopen previously adjudicated decisions without material contrary evidence. `CONSOLIDATOR` closes from existing evidence without repeating prior stages.
- **Proportional audit & closure:** audit is proportional to risk and scope. One consolidated corrective round is the standard; close when no critical/material defect remains in scope (do not convert known documented limitations into endless rework).
- Auditor (`REEVALUATOR`) is strictly **read-only** against the immutable audit target and preserves genuine sequential *blind first pass* (`DEC-002`).
- `main` remains the consolidated, known-good line. Merge, release, push, and destructive operations require explicit operator authorization.
- Preserve all staged changes, unstaged tracked changes, untracked files, and user-created artifacts.

## Operational profiles

- **`LIGHT`:** read-only checks, small docs/typos; 1 final acceptance gate; inline rulings allowed.
- **`STANDARD`** *(default)*: bounded features, fixes, refactors; pre-execution and post-audit gates; append-only ledger active.
- **`CRITICAL`:** security, persistence, public contracts, releases, merges to `main`; **mandatory sequential blind first pass**, full append-only ledger, and separation of `implemented_by` from `verified_by`.

## Core guarantees & limits

- **Serial allocation:** unique message identity is `(stream_id, serial)`, with operator-allocated `stream_id`, strictly monotonic `NNN` within the stream independent of date (`YYYYMMDD`), non-reuse, and explicit gap declarations (`DEC-001`).
- **Blind first pass:** sequential information disclosure, not a boolean flag alone (`DEC-002`).
- **Ledger & compaction:** canonical JSON serialization with reproducible `SHA-256` digest over compacted historical segments; active `OPEN` findings are never compacted out (`DEC-003`).
- **Finding identity:** immutable IDs; material claim changes create a new linked finding; severity changes require an explicit ledger reclassification event (`DEC-004`).
- **WIP preservation:** compares `staged`, `unstaged`, and `untracked` independently; path lists alone do **not** prove byte integrity (`DEC-005`).
- **Legacy `2.x` compatibility:** read-only compatibility with version-specific parsing; never require `4.0.1`-only fields from `2.x` envelopes (`DEC-006`).
- **Operator authorization:** `OPERATOR_AUTHORIZED` must cite an explicit operator declaration, scope, and authorized operation; structural validation does **not** authenticate human identity (`DEC-007`).
- **Terminator:** `end` must be the final direct key inside the `bilateral_*` envelope root mapping, verified both lexically at the envelope's indentation level and via YAML parsing, using the canonical `end.status` enum (`IN_PROGRESS | AWAITING_OPERATOR | RECOVERY_REQUIRED | CLOSED`) and distinct diagnostics (`TRUNCATED`, `MISSING_END_KEY`, `MALFORMED_YAML`) (`DEC-009`).

## Completion

A cycle is complete only when the operator's acceptance criteria are met, applicable checks have been run, material findings are resolved or explicitly accepted, `end.status: CLOSED` (`end.complete: true`) is emitted by `CONSOLIDATOR`, and the return reports all multidimensional Git, validation, and risk fields defined in `references/output-contract.md`. Intermediate messages use `end.status: IN_PROGRESS` (or `AWAITING_OPERATOR` / `RECOVERY_REQUIRED` on halt) and never imply cycle closure. Never claim external factual verification from structural checks alone.
