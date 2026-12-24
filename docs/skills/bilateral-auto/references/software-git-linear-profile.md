---
profile: software-git-linear
protocol: BILATERAL
version: 2.5.0
status: normative
default_for: software-repository-tasks
---
# Software Git Linear Profile

## 1. Intent and defaults
Optimized for one human maintainer assisted by multiple AI agents. Default topology: one repository checkout; one active development branch per objective; one active writer at a time; agents take serial turns in the same workspace; no worktree, fork, PR, or parallel feature branch unless a concrete need justifies it.
This is a default, not a Git law. Use another topology only for genuine parallel isolation, protected review, release policy, or explicit operator requirement. Explain complexity and integration plan first.

## 2. Repository state model
Do not conflate: (1) working tree (modified/untracked content); (2) index (staged changes); (3) local commits; (4) remote-tracking refs (last fetched view); (5) actual remote branch; (6) other workspaces/worktrees with independent WIP.
A clean tree does not prove current history. Matching HEAD does not prove a clean tree. Fetch does not integrate. A branch without upstream can be compared to an explicitly named remote ref.

## 3. Preflight — inspect before writing
Run and report:
```bash
pwd
git rev-parse --show-toplevel
git remote -v
git status --short
git branch --show-current
git rev-parse HEAD
git log -1 --format='%H%n%cI%n%s'
git branch -vv
git fetch origin
git status -sb
```
Use actual remote name if not `origin`. Never disclose credentials embedded in remote URLs.
Establish repository root/remote, branch/full HEAD, agreed base and target ref, upstream, ahead/behind, staged/modified/deleted/untracked paths, and other relevant workspaces.
With upstream:
```bash
git rev-list --left-right --count HEAD...@{upstream}
```
Without upstream, compare explicitly:
```bash
git rev-list --left-right --count HEAD...origin/<intended-branch>
```
Fetch before comparing potentially stale refs. Branch names and abbreviated SHAs do not prove equivalence.

## 4. Synchronization and handoff
Before each agent write turn: (1) previous agent stops writing and reports branch, full HEAD, status, paths, commit/push actions; (2) incoming agent fetches and inspects live checkout; (3) compare repository, branch, HEAD, intended remote ref, divergence, dirty paths; (4) if drift exists, stop—do not resolve via pull, switch, stash, reset, or rebase without authorization; (5) proceed only after reconciliation.
Use one active writer. The operator coordinates turns. Silence does not prove another agent has stopped.

## 5. Linear objective lifecycle
Typical sequence: baseline agreed consolidation branch; create one objective branch from agreed base when needed; plan scope/architecture/acceptance/risks; implement smallest coherent change; create authorized coherent commits as checkpoints; validate focused and relevant regression suites; independently adjudicate material correctness/security/architecture risks; integrate after acceptance and explicit authorization; release only with separate authorization; begin next objective from updated consolidation state.
Projects may enter at any step. Do not force a new branch when operator requests current branch or project convention requires otherwise.

## 6. Branch and workspace rules
Continue existing active objective branch when asked. Do not create a branch merely because another AI is involved. Do not create a worktree to avoid understanding a dirty tree. Do not switch with uncommitted work without an approved safe plan. Inspect destination paths before writing; never overwrite unknown WIP. Worktrees are for genuine concurrent isolation; assign owner/branch and define integration/rollback first. PRs are optional review mechanisms, not mandatory solo-development milestones.

## 7. Implementation and scope
Before coding establish behavior/non-goals, interfaces/contracts, compatibility, affected modules/data flow, failure modes, security boundaries, observability, acceptance tests, and rollback. Prefer existing project patterns. Avoid broad refactors bundled into features. Scope expansion requires approval.

## 8. Validation
Use risk-based validation: unit tests for local logic; integration tests for boundaries/adapters; end-to-end tests for critical user flows; static/type/lint/security checks as relevant; manual checks only where automation cannot establish the property.
Report exact command, environment, scope, result, and limitations. Distinguish not-run, skipped, failed, flaky, and passed. Test postconditions, not only process exit codes. For codecs/formats/metadata/migrations/external tools validate output semantics and round-trip invariants. Avoid full-suite runs after every trivial edit; run focused checks during iteration and agreed comprehensive gate at milestone. Never weaken tests or hide failures.

## 9. Commit, push, and integration gates
Separate authorizations: commit creates local history; push publishes commits but does not merge; merge/rebase integrates history; tag/release/deploy publishes a version or operational artifact.
Before commit inspect staged diff and stage only intended files. Before push fetch and verify remote target has not advanced; push only intended branch. Never force-push without explicit approval. Before integration verify acceptance, tests, base/head, conflicts, and WIP. Do not merge merely because branch is complete.

## 10. Recovery and stop conditions
Never run `reset --hard`, `clean`, destructive checkout, force push, history rewrite, or broad stash/pop without explicit authorization and verified recovery plan.
Stop if repository/remote differs; branch/HEAD drift is unexpected; base/upstream unknown; dirty/untracked files may be overwritten; another agent may still write; conflicts/non-fast-forward updates appear; tests reveal out-of-scope security/architecture issues; dependencies raise licensing/privacy/cost/supply-chain concerns; or action exceeds authorization.
Prefer reversible actions and narrow diffs. Never delete another workspace without checking ownership/state.

## 11. Return checklist
Report repository root/remote (no secrets), branch/full HEAD/base/upstream/ahead-behind, clean/dirty state and all changed/untracked paths, other workspaces inspected or not, changed files, exact commands/tests/results, commit/push/merge/tag/release/deploy status, authorization deviations, unresolved risks, and next recommendation.

## 12. Operator overrides
Operator may explicitly choose direct work on `main`, another topology, worktrees, PRs, parallel execution, or another Git host. Follow if safe and coherent. Do not repeatedly argue for complexity against explicit operator preference.
