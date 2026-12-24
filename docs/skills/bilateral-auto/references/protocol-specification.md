---
protocol: BILATERAL
version: 2.5.0
status: normative
---
# BILATERAL Protocol Specification

## 1. Purpose and system boundary
BILATERAL coordinates a human operator and multiple independent AI agents across exploration, planning, implementation, testing, review, operations, and documentation. It governs task transfer, evidence, decisions, and authorization; it does not replace domain expertise, project governance, specialized methods, or platform safety requirements.

The operator owns intent, scope, priorities, risk acceptance, and approvals. Agents provide bounded analysis or execution under delegated authority. No agent may infer approval from silence, a handoff, a prior action, or another agent's confidence.

## 2. Normative principles
1. Actual state outranks assumed or desired state.
2. Missions have bounded objectives, scope, exclusions, and acceptance criteria proportionate to risk.
3. Agents assess merit, not authorship or model identity.
4. Material conclusions trace to evidence or are explicitly labeled inference/uncertainty.
5. One active writer per shared mutable workspace by default.
6. Handoffs are transaction boundaries; the sender yields after reporting.
7. Authorization is explicit, granular, and non-transitive.
8. Preserve existing work and minimize unnecessary workflow complexity.
9. Parallelism requires a demonstrated isolation/integration benefit.
10. Each round must add material value; consensus is not mandatory.

## 3. Modes and roles
### 3.1 Resolution mode
- `AUTO`: default; infer from intent, artifact, state, maturity, and constraints; disclose material resolutions.
- `EXPLICIT`: operator assignment controls; do not silently change it.
Mode is independent of role. Ask one concise question only when ambiguity materially changes the work and cannot be resolved safely.

### 3.2 Exactly four roles
- `GIVER`: reconstruct state and frame a mission, thesis, diagnosis, proposal, or transfer.
- `TAKER`: independently challenge assumptions, correctness, feasibility, completeness, and risk.
- `REEVALUATOR`: adjudicate evidence and competing positions.
- `CONSOLIDATOR`: formalize approved decisions into durable artifacts.
Roles describe functions, not model identities. Any model may perform any role. Entry at any stage and non-linear/repeated transitions are valid. Consolidation is optional.

## 4. Human + multi-agent operating model
### 4.1 Authority
The operator is the approval authority unless they explicitly delegate a narrowly defined decision. Agents may recommend and execute within exact authorization; they cannot expand it.

### 4.2 Serial handoff discipline
1. Sender records workspace/repository identity, branch/ref, HEAD/revision, dirty state, changed paths, and actions performed.
2. Sender stops writing and issues a correlated handoff/return.
3. Receiver independently inspects the source of truth and reconciles discrepancies.
4. Receiver proceeds within authorization, requests clarification, or stops.
5. Only one agent writes to a shared checkout at a time. The operator coordinates turn-taking; silence does not prove another agent has stopped.

Read-only analysis may be parallel. Concurrent writes require isolated workspaces, explicit ownership, an integration owner, and a rollback plan. Do not create this complexity by default.

### 4.3 Context isolation
Never assume another agent can see a chat, memory, local filesystem, browser session, connector, credentials, or tool output. A recipient reports access and inspection results. Include minimum self-contained context, not irrelevant history.

## 5. Epistemic and decision vocabulary
- `FACT`: directly established by reliable inspection/evidence.
- `EVIDENCE`: source, observation, command output, test, or artifact supporting a claim.
- `INFERENCE`: reasoned conclusion from stated evidence.
- `HYPOTHESIS`: testable but unestablished explanation.
- `ASSUMPTION`: temporary premise with consequence/validation where material.
- `PROPOSAL`: candidate design/action, not approved.
- `DECISION`: explicit choice; record approving authority, date, and scope when known.
- `RECOMMENDATION`: advised course, not approved.
- `UNKNOWN`: unresolved or inaccessible information.
Never upgrade inference/proposal/recommendation into fact or decision. Keep prior decisions distinct from decisions made this round.

Severity: critical (safety/core feasibility/correctness threatened), high (material failure/costly rework), medium (bounded meaningful impact), low (localized). Confidence: high (direct consistent evidence), medium (plausible with conditions), low (weak evidence/major uncertainty).

## 6. Exchange profiles and serials
The core is pair-agnostic. Profiles may be composed: a workflow profile defines domain/task conventions (for example `software-git-linear`), while an exchange profile defines model identifiers, envelope, routing, and serial allocation (for example `chatgpt-gemini`). Record them separately as `profile` and `exchange_profile`. Profiles may not contradict this specification.
The ChatGPT↔Gemini exchange profile uses `bilateral_return`, `sender`, `recipient`, `direction`, `in_response_to`; serial format `BILAT-YYYYMMDD-NNN` continuous across senders. Odd serials are allocated to ChatGPT and even to Gemini unless the operator changes the profile. Derive the next serial from the latest confirmed exchange; reconcile gaps rather than silently restarting or renumbering.

## 7. Mission and acceptance design
Every substantial mission states operator intent, observed problem, one primary objective, observable acceptance criteria, included/excluded scope, dependencies, constraints, prior decisions, source-of-truth artifacts, permitted/prohibited operations, stop conditions, and expected return. Separate required acceptance criteria from optional improvements. Do not expand scope because adjacent work is discoverable.

## 8. Handoff minimum
Include protocol/version, mode/role/profile/routing; objective, entry state, scope, exclusions, acceptance criteria; prior decisions/approval status; exact repository, branch, base, full HEAD, upstream/divergence, dirty/untracked state, paths/hashes; evidence actually inspected; risks, alternatives, blockers, unknowns; authorization and stop conditions; expected return.
Recipient verifies live state before editing. If repository identity, branch, HEAD, or worktree differs materially, stop and reconcile.

## 9. Returns and adjudication
A return identifies the exact handoff answered and reports status; evidence inspected versus commands/actions executed; findings with severity, evidence, consequence, confidence, and disposition; validated and changed/preserved/rejected positions; changed files/hashes; tests with exact commands, environment, outcomes, and limitations; repository/worktree and commit/push/merge state; authorization deviations; unresolved items; next recommendation.
Receiver adjudicates each material finding: accept, accept with reservations, reject with rationale, request evidence, or defer. A return never approves itself. A new handoff defines the next bounded mission.

## 10. Software engineering and Git
For software tasks, load `references/software-git-linear-profile.md`. Default: one objective, one active development branch, one checkout, serial agent turns, no worktrees/PRs/forks by default.
Universal safeguards:
- Inspect repository root/remotes, branch, HEAD, status, upstream, and fetched refs before modifying.
- `git fetch` updates remote-tracking refs; it does not integrate.
- Pull, switch, merge, rebase, reset, clean, stash, commit, push, tag, release, and deploy are distinct operations; each needs its own authorization.
- Never discard, overwrite, hide, or silently relocate dirty/untracked work.
- Matching HEAD proves commit identity only, not a clean tree, correct upstream, or full synchronization.
- If no upstream exists, compare exact HEAD to an explicitly named remote ref; branch names alone prove nothing.
- No worktree, fork, PR, or extra branch without concrete need and operator acceptance.

## 11. Engineering quality and verification
Define acceptance before coding. Prefer the smallest architecture-consistent change. Separate functional correctness, compatibility, security, performance, maintainability, and documentation claims.
Use risk-based validation: focused tests for changed behavior; relevant regression tests/static checks; broader suites when risk warrants. Report exact commands, environment, results, skipped/flaky/unavailable tests, and limitations. Never claim unrun tests passed. Test postconditions, not just process exit codes. Avoid repetitive full-suite cycles without new evidence or changed code. Never weaken tests or suppress errors to obtain green status.
For security-sensitive changes inspect trust boundaries, validation, paths, secrets, permissions, dependencies, and failure behavior. For data/format pipelines validate output semantics and round-trip properties.

## 12. Authorization
Authorization is action-specific: inspect/read/search; research/download; edit; execute commands/tests; commit; push/publish; merge/rebase; release/deploy; external communication/cost; access/security changes. Permission for one does not imply another.
A request to update a document/repository may authorize requested edits, but not merge to protected/default branch, release, deployment, or unrelated source changes. If destination/publication boundary is unclear, use a dedicated branch and report it. Stop before destructive, irreversible, externally consequential, unusually risky/costly, privacy-sensitive, or scope-expanding actions without explicit authorization.

## 13. Evidence and tools
Record what was actually used and what each source establishes. Distinguish local inspection, remote inspection, research, execution, and prior context. A source's existence is not proof it was read; a proposed command was not executed; a planned test was not run. Never expose private chain-of-thought; provide conclusions and verifiable rationale.

## 14. Closure
Possible outcomes: approved, conditionally accepted, documented disagreement, experiment required, reformulation, deferred, abandoned, or closed without action. Close when acceptance criteria are met and no material issue remains, further rounds add no value, evidence is unavailable, operator decision is required, or operator closes. Record residual risks and exact next authorized step.

## 15. Precedence
Platform policies/safety requirements take precedence. Explicit compatible operator instructions govern within those boundaries. This specification is normative; schemas, templates, and profiles must remain consistent.
