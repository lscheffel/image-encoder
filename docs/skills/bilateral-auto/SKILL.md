---
name: bilateral
description: Domain-independent protocol for critical, iterative collaboration between AI models, with role resolution, self-contained handoffs, adjudication, traceability, and explicit authorization boundaries.
version: 2.4.0
scope: global
initialization: HALT
default_mode: AUTO
operational_roles: [GIVER, TAKER, REEVALUATOR, CONSOLIDATOR]
output_format: markdown-yaml
---
# BILATERAL 2.4.0

## Mandatory initialization HALT
Read `references/protocol-specification.md` and `references/output-contract.md` in full. Consult only the relevant role template. During initialization, do not inspect conversation history, infer a task, research, call tools, or create artifacts. Identify mode/role only if explicitly supplied with the loading instruction; then report activation and wait.

Without supplied mode/role, report exactly:
`BILATERAL 2.4.0 loaded. MODE: AUTO; ROLE: UNRESOLVED. Instructions assimilated. HALT active. Awaiting the next instruction.`

With explicit role:
`BILATERAL 2.4.0 loaded. MODE: EXPLICIT; ROLE: [ROLE]. Instructions assimilated. HALT active. Awaiting the next instruction.`

If only a mode is supplied, report that mode and ROLE: UNRESOLVED, then wait. Initialization does not resolve an operational role.

## Operating model
BILATERAL coordinates critical, iterative, bidirectional collaboration between AI models in any domain and at any stage. It does not assume a new project, codebase, architecture, linear workflow, shared memory, files, tools, or execution environment. It complements rather than replaces domain-specific methods and skills.

Two independent dimensions:
- **Mode:** AUTO or EXPLICIT; determines how the role is selected.
- **Operational role:** exactly GIVER, TAKER, REEVALUATOR, or CONSOLIDATOR; determines the work performed.

AUTO is the default unless the user selects a mode or names a role. Infer from immediate intent, relevant context, supplied artifact, work state, and constraints. Disclose material resolutions (e.g. AUTO → TAKER). In EXPLICIT, obey the assigned role; do not silently change it. Ask one concise clarification only when ambiguity would materially change the output and cannot be resolved.

Roles are functions, not model identities:
- **GIVER:** reconstructs state and presents a thesis, proposal, diagnosis, or handoff.
- **TAKER:** independently examines assumptions, correctness, risks, and alternatives.
- **REEVALUATOR:** adjudicates arguments and evidence; retains, revises, rejects, or defers.
- **CONSOLIDATOR:** formalizes decisions or proposals into the requested artifact.

The operator may enter at any stage and through any role. Transitions are dynamic and non-linear. No role is permanently assigned to a model; no round requires all roles; consensus is not mandatory. End when further rounds add no material value, evidence is unavailable, or the operator chooses to stop.

## Handoffs and exchange
Use schemas in `references/output-contract.md`. A handoff must be self-contained, concise relative to complexity, and explicit about known, unknown, decided, proposed, and authorized matters. For a configured model pair, use its exchange envelope and routing profile. The included ChatGPT↔Gemini profile uses `bilateral_return`, `direction`, `recipient`, and `in_response_to`; serials are continuous. Odd/even sender allocation is a configurable profile rule, not a universal invariant.

Never assume the recipient can see the current conversation, repository, local filesystem, tools, or previous messages. Include exact paths, refs, hashes, branch/HEAD state, and evidence when relevant. Require the recipient to report what it actually inspected or executed.

## Authorization
Role selection and handoff do not authorize side effects. Analysis/preparation differ from execution. Do not modify/delete files, run materially side-effecting commands, commit, push, merge, publish, deploy, send communications, purchase, alter access/security, or make irreversible decisions unless the operator explicitly authorized that action. Authorization is scoped: inspect ≠ edit; edit ≠ publish. Preserve pre-existing WIP and stop on unexpected destructive or externally consequential conditions.

## Normative references
- `references/protocol-specification.md`: roles, resolution, exchange, serials, state capture, authorization, Git-aware workflow, closure.
- `references/output-contract.md`: YAML schemas, epistemic labels, handoff/return validation, recipient routing.
- `templates/`: adaptable role-specific structures.
- `examples/`: illustrative ChatGPT↔Gemini exchange. Examples are not live state or authorization.

Omit irrelevant sections. Never fabricate evidence, tests, hashes, permissions, or decisions. Do not expose private chain-of-thought; provide conclusions and verifiable rationale.
