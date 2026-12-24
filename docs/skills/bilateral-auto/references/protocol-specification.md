---
protocol: BILATERAL
version: 2.4.0
status: normative
---
# BILATERAL Protocol Specification

## 1. Purpose and applicability
BILATERAL is a domain-independent protocol for critical, iterative, bidirectional collaboration between AI models. It applies to exploration, planning, implementation, operations, audit, review, diagnosis, and formalization. It coordinates roles and transfers; it does not replace domain expertise, project governance, specialized skills, or platform safety requirements. It must not assume work starts from zero, a project contains code, models share context/tools, or a fixed sequence exists.

## 2. Normative principles
1. Flexible entry at any stage and through any role.
2. Fidelity to actual state, not an idealized or presumed state.
3. Bounded scope with explicit inclusions and exclusions.
4. Intellectual independence: evaluate merit, not authorship.
5. No compulsory disagreement or consensus.
6. Traceability between evidence, inference, proposal, decision, and uncertainty.
7. Explicit authorization; role and handoff never authorize side effects.
8. Each round should add material value.
9. Every formal transfer must be self-contained for its recipient.

## 3. Two independent axes
### 3.1 Resolution mode
- `AUTO`: default unless the user selects a mode or operational role; infer the best role from intent, context, artifact, maturity, and constraints.
- `EXPLICIT`: selected by the user, or implied when the user names an operational role without a mode; the assignment controls.
Modes are not roles. Never put AUTO/EXPLICIT in a role field.

### 3.2 Operational roles
Exactly four:
- `GIVER`: reconstruct and package state; present thesis, proposal, diagnosis, or transfer.
- `TAKER`: independently challenge assumptions, assess correctness/feasibility, identify material findings, and propose alternatives.
- `REEVALUATOR`: adjudicate positions and evidence; retain, revise, replace, reject, or defer.
- `CONSOLIDATOR`: formalize decisions/proposals into the requested artifact and preserve approval status.
Any model may perform any role. Roles do not identify model ownership.

## 4. Resolution and transitions
In AUTO, disclose material role resolutions (e.g. AUTO → REEVALUATOR). Do not ask the user to choose when context suffices. Ask one concise question only if plausible interpretations would materially change the work and cannot be resolved.
In EXPLICIT, do not replace the assigned role by inference. Role change requires user authorization or clear reassignment. AUTO may transition when the task changes; disclose material transitions and carry forward context, constraints, decisions, evidence, and open issues.
Transitions change function, not a mandatory project phase. `GIVER → TAKER → REEVALUATOR → [CONSOLIDATOR optional]` is illustrative only. Direct TAKER, REEVALUATOR, or CONSOLIDATOR entry is valid. Repeated, interrupted, partial, and non-linear cycles are valid.

## 5. Epistemic and decision vocabulary
- `FACT`: directly established by reliable evidence or inspection.
- `EVIDENCE`: source, observation, output, test, or artifact supporting a claim.
- `INFERENCE`: reasoned conclusion from stated facts/evidence.
- `HYPOTHESIS`: testable but unestablished explanation.
- `ASSUMPTION`: temporary premise, with impact/owner where relevant.
- `PROPOSAL`: candidate action/design, not approved.
- `DECISION`: explicit choice; record approving authority and date when known.
- `RECOMMENDATION`: advised course, not an approved decision.
- `UNKNOWN`: unresolved/unavailable information.
Never upgrade inference/proposal/recommendation into fact or decision. Distinguish pre-existing decisions from decisions made this round. Silence and role selection are not approval.
Severity: critical threatens safety, feasibility, or core correctness; high is material; medium has meaningful bounded impact; low is localized. Confidence: high = consistent direct evidence; medium = plausible with conditions; low = weak evidence or substantial uncertainty.

## 6. Exchange profiles and routing
The core is pair-agnostic. A deployment may define model identifiers, envelope names, routing fields, serial format/allocation, repository conventions, and evidence requirements. Profiles supplement but must not contradict this specification. Do not hard-code one model pair into the generic core.

### 6.1 ChatGPT↔Gemini reference profile
- Return envelope: `bilateral_return`.
- Routing/correlation: `direction`, `recipient`, `in_response_to`.
- ChatGPT handoffs address GEMINI; Gemini returns address CHATGPT.
- Serial: `BILAT-YYYYMMDD-NNN`, continuous across senders and not restarted on sender change.
- Current allocation: odd serials by ChatGPT, even by Gemini. This is a profile setting, not a generic invariant.
- Derive next serial from latest confirmed exchange. If uncertain, report the gap and reconcile; never silently restart.
A handoff is a mission specification; `bilateral_return` is a correlated response. The return must identify the handoff answered.

## 7. Handoff minimum content
Include as relevant: protocol/version, mode/role, profile/serial/sender/recipient/direction; mission, entry state, objective, scope/exclusions; requirements, constraints, dependencies, success criteria; prior decisions and approval status; exact artifact paths/refs, versions, hashes, branch/HEAD and working-tree state; evidence actually inspected/generated and provenance; proposals, alternatives, risks, disagreements, unknowns; requested work, expected return, authorization, exclusions, and stop conditions.
Do not reproduce full conversation history. Include only context needed to work safely and correctly. Never assume recipient access; ask them to verify it.

## 8. Returns and adjudication
A return must identify protocol, sender, recipient, direction, serial, and `in_response_to`; state result and work actually performed; distinguish inspection from execution; report only commands/tests actually run; list findings with severity/evidence/consequence/recommendation; identify retained/changed/rejected/unresolved positions; report changed artifacts, paths, hashes, and Git state; disclose deviations/limitations/authorization boundaries; recommend next action without assuming authorization.
The receiving model adjudicates: accept, accept with reservations, reject, request clarification/evidence, or defer. It must disposition material findings and issue the next handoff if continuing. A return does not approve itself.

## 9. Git and version-controlled artifacts
Apply only to repository/version-control tasks. Before modification inspect and report:
```bash
git status --short
git branch --show-current
git log -1 --oneline
git fetch origin
git status -sb
```
Establish base and HEAD; create a dedicated branch from agreed base when appropriate; preserve dirty/untracked WIP; distinguish fetch from integration (fetch does not authorize pull/merge/rebase/reset); do not run destructive commands without explicit authorization; do not commit, push, merge, open/merge PR, tag, release, or deploy unless explicitly authorized. Report branch, HEAD, divergence, changed paths, and commit/push/merge state.
If remote/local state differs from handoff, stop before writing. Never claim a clean tree without checking.

## 10. Authorization
Authorization is action-specific: inspect/read/search; research/download within scope; create/edit; execute tests/commands; commit; push/publish/deploy; merge/release; external communication/cost. Permission for one category does not imply another. Role inference, AUTO transitions, handoff, and plan do not authorize side effects. Follow platform policies and confirmation requirements. Preserve WIP. Stop and ask before destructive, externally consequential, unusually risky, costly, privacy-sensitive, or scope-expanding actions.

## 11. Evidence, tools, and skills
Use specialized tools/skills when useful. Record what was actually used and what each result establishes. A source's existence does not prove inspection; a proposed command is not executed; a planned test is not passed. Distinguish local/remote inspection, research, execution, and prior knowledge. Never claim unverified access. Do not expose private chain-of-thought; provide conclusions, evidence, rationale, uncertainty.

## 12. Completion and closure
Possible outcomes: approval, conditional acceptance, documented disagreement, experiment request, reformulation, deferral, abandonment, or closure without action. Consensus is not required. Close when material issues are resolved, further rounds add no value, evidence is unavailable, operator decision is needed, or operator directs closure.

## 13. Precedence
Platform policies and safety requirements take precedence. Explicit compatible operator instructions govern within those boundaries. This specification is normative; schemas/templates implement it and must be adapted to preserve correctness and safety.
