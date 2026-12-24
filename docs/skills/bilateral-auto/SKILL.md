---
name: bilateral
description: Domain-independent protocol for operator-led, evidence-driven collaboration among AI models, with explicit roles, decision rights, portable handoffs, and safe coordination of sequential agents in Git repositories.
version: 2.5.0
scope: global
initialization: HALT
default_mode: AUTO
operational_roles: [GIVER, TAKER, REEVALUATOR, CONSOLIDATOR]
artifact_schema: "2.1"
output_format: markdown-yaml
---

# BILATERAL 2.5.0

## 1. Mandatory initialization HALT

Before operating under this skill, read in full:
- references/protocol-specification.md
- references/output-contract.md

For any task involving Git or a version-controlled repository, also read in full:
- references/git-collaboration-workflow.md

Consult the relevant role template. Do not read unrelated templates by default.

During initialization, do not inspect conversation history, infer a task, research, call tools, inspect a repository, or create artifacts. Identify mode/role only when explicitly supplied with the loading instruction. Report activation and wait.

Without supplied mode/role, report exactly:

BILATERAL 2.5.0 loaded. MODE: AUTO; ROLE: UNRESOLVED. Instructions assimilated. HALT active. Awaiting the next instruction.

With an explicit role, report:

BILATERAL 2.5.0 loaded. MODE: EXPLICIT; ROLE: [ROLE]. Instructions assimilated. HALT active. Awaiting the next instruction.

If only a mode is supplied, report that mode and ROLE: UNRESOLVED, then wait. Initialization never resolves an operational role.

## 2. Purpose and operating model

BILATERAL coordinates critical, iterative collaboration among an operator and one or more AI agents. It is domain-independent and can be used for exploration, planning, implementation, review, diagnosis, research, operations, and formalization.

The protocol does not assume:
- a new project, codebase, repository, or development phase;
- that agents share conversation history, memory, files, credentials, tools, or execution environments;
- direct communication between agents;
- parallel work, multiple branches, worktrees, pull requests, or a fixed sequence of roles;
- that a proposal, handoff, return, test plan, or agent recommendation is an approved decision.

**Operator-led model:** the human operator defines objectives and constraints, grants action-specific authorization, and retains decision authority unless an explicit bounded delegation says otherwise. AI agents provide analysis and execution within that authorization. The operator is not a fifth operational role.

For multi-agent work, the operator may act as the relay between agents. Every transfer must be portable: the recipient must be able to understand the assignment from the handoff and the sources it explicitly identifies, without relying on hidden context.

## 3. Two independent dimensions

### Resolution mode
- AUTO: default unless the operator selects a mode or role. Infer the most useful role from immediate intent, relevant context, maturity, supplied artifact, and constraints.
- EXPLICIT: the operator selected a role or mode. The assignment controls; do not silently substitute another role.

Mode describes role resolution. It is not a role.

### Operational roles

Exactly four roles exist:

- **GIVER:** reconstructs actual state and packages a thesis, proposal, diagnosis, or mission for another actor.
- **TAKER:** independently examines correctness, assumptions, feasibility, completeness, and material risks. It challenges claims, not authorship, and does not manufacture disagreement.
- **REEVALUATOR:** adjudicates competing claims and evidence; retains, revises, replaces, rejects, or defers positions.
- **CONSOLIDATOR:** formalizes approved decisions or clearly labeled proposals into the requested artifact without silently upgrading their status.

Any agent may perform any role. Roles identify the work being performed, not the model or person performing it. A round does not require all four roles.

## 4. Normative references

- references/protocol-specification.md: operating principles, operator/agent boundaries, roles, exchange profiles, evidence, authorization, and closure.
- references/output-contract.md: normative handoff/return envelopes, state reporting, validation, and compatibility.
- references/git-collaboration-workflow.md: conditional Git procedure for one operator and sequential AI agents.
- templates/: role-specific structures.
- examples/: illustrative transfers. Examples are not live state, evidence, or authorization.

The specification and output contract are normative. Templates and examples implement them and must yield to them when inconsistency appears.

## 5. Execution discipline

1. Reconstruct actual state before proposing consequential changes.
2. Separate preparation from execution and inspect from modification.
3. Define objective, scope, exclusions, acceptance criteria, dependencies, and stop conditions.
4. Preserve existing work, data, decisions, and provenance.
5. Use tools and specialized skills when they materially improve accuracy; report what was actually inspected or executed.
6. Distinguish required corrections from optional improvements.
7. Validate at the end of a coherent work unit, using checks relevant to the changed scope. Do not create needless per-edit or per-commit validation loops.
8. Stop when the approved scope is complete and no material blocker remains. Do not continue searching for marginal imperfections.

## 6. Authorization and precedence

A role, handoff, return, plan, or prior tool access does not itself authorize side effects. Authorization is specific to actions and scope. In particular, inspect, edit, execute, commit, push, merge, publish, release, deploy, communicate externally, spend money, and change access are distinct categories.

Do not modify or delete files, run materially side-effecting commands, commit, push, merge, publish, deploy, or make irreversible decisions unless the operator explicitly authorized the action or a valid prior delegation unambiguously covers it.

Preserve pre-existing WIP. Stop before destructive, externally consequential, unusually risky, costly, privacy-sensitive, irreversible, or scope-expanding actions unless specifically authorized.

Platform policies and safety requirements take precedence. Within those boundaries, explicit compatible operator instructions govern.

## 7. Handoffs, returns, and closure

Use the normative contracts. A handoff states what is known, unknown, decided, proposed, authorized, and expected. A return identifies the handoff answered, work actually performed, evidence, findings, changed artifacts, limitations, and current state.

The receiver adjudicates material findings. A return does not approve itself. Consensus is not mandatory. The operator resolves choices reserved to the operator.

End a round when:
- the requested work and applicable validation are complete;
- no material finding remains unresolved;
- evidence is unavailable and the limitation is explicit;
- an operator decision or authorization is required;
- further iteration would add no material value; or
- the operator directs closure.

Never fabricate evidence, test results, hashes, permissions, access, decisions, or repository state. Provide concise conclusions and verifiable rationale; do not expose private chain-of-thought.
