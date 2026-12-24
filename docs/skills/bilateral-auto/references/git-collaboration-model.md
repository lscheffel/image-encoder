# Git Collaboration Model (`4.0.1`)

## 1. Default topology

Use the simplest topology that supports the objective:
- One repository.
- One active objective.
- One development branch for that objective.
- One writer at a time.
- Serial model handoffs; independent audits are read-only.
- `main` remains the consolidated line.

The normal lifecycle is: establish objective branch from current `main` → implement in bounded commits → audit → operator acceptance → merge objective branch into `main` → tag/release when explicitly in scope → create the next objective branch.

Do not introduce worktrees, parallel branches, forks, or PRs by habit. They are optional mechanisms, not protocol requirements. A concrete need or operator instruction must justify them.

## 2. Git state is multidimensional

Record and compare (using the typed `repository` and `worktree_state` schemas defined in `references/output-contract.md`):
1. Repository identity and `origin`.
2. Current branch.
3. Full local `HEAD` SHA (`head_sha`, `head_changed`, `head_change_reason`).
4. Upstream tracking ref, if configured (`UPSTREAM_NOT_CONFIGURED` otherwise).
5. Remote branch SHA.
6. Ahead/behind counts, when an upstream exists.
7. Staged changes (`worktree_state.staged`).
8. Unstaged tracked changes (`worktree_state.unstaged`).
9. Untracked files and directories (`worktree_state.untracked`).

A clean `git status` does not prove the correct repository or branch. Matching local and remote HEAD does not prove the working tree is clean. Fetch does not transfer uncommitted changes.

**Byte-integrity caveat (`DEC-005`):** recording `staged`, `unstaged`, and `untracked` path lists detects path disappearance, unexpected additions, and undeclared moves across states, but path lists alone **do not prove byte-for-byte content integrity**. When byte integrity is material, verify hashes or diff digests explicitly (Level 4).

## 3. Standard read-only synchronization check

```bash
git status --short
git branch --show-current
git rev-parse HEAD
git remote -v
git fetch origin
git status -sb
git diff --cached --name-only
git diff --name-only
git ls-files --others --exclude-standard
```

If no upstream is configured, inspect the exact remote branch:
```bash
git ls-remote --heads origin <branch-name>
```

Compare the returned SHA with local `HEAD`. Report `UPSTREAM_NOT_CONFIGURED`; do not set an upstream merely to simplify reporting. If the remote branch does not exist, report that fact; do not publish it without authorization.

For a known upstream, use `git status -sb` and, when needed:
```bash
git rev-list --left-right --count HEAD...@{upstream}
```
The first count is local-only commits; the second is upstream-only commits.

## 4. Operation classes

### Read-only inspection
Examples: `status`, `log`, `diff`, `show`, `rev-parse`, `branch --show-current`, `remote -v`, `ls-remote`, and `fetch` (updates remote-tracking refs only).

### Working-tree or index mutation
Examples: edit/write, `add`, `restore`, `switch`, `checkout`, `stash`, `reset`, `clean`. These can affect user work and require scope-specific authorization. `restore`, `reset`, and `clean` can discard work; do not use them to resolve a collision.

### Repository-history or remote mutation
Examples: `commit`, `push`, force-push, merge, rebase, branch creation/deletion, tag, release, and deploy. Require explicit authorization for the specific operation.

## 5. WIP and collision protocol (`DEC-005`)

Before writing to a path:
1. Inspect whether it exists and whether Git tracks it.
2. Inspect `staged`, `unstaged`, and `untracked` sets independently.
3. Compare remote content when the same path exists remotely.
4. Preserve the original bytes until reconciliation is complete.

Pairwise comparison across envelopes **MUST** check all three sets independently:
- Preexisting files in `staged`, `unstaged`, or `untracked` must remain in their set unless a legitimate, declared transition occurred (for example, an authorized `git add` moving an allowed path from `unstaged`/`untracked` to `staged`, or an authorized `commit` clearing `staged`).
- Disappearance or unexpected migration of a preexisting path is a collision/integrity finding; halt and report.

If a remote file would collide with a local untracked file, stop. Do not pull, checkout, clean, stash, overwrite, or stage blindly. Keep unrelated WIP outside the scope of the objective.

## 6. Concurrent writer invariant

Only one agent/operator writes to the shared objective branch at a time. Before taking writer ownership:
- obtain the previous writer's completed handoff with `writer_ownership.previous_writer_stopped: true`;
- fetch (when authorized) and inspect the branch;
- verify the exact current HEAD;
- confirm no other writer is active.

When working alongside a parallel front on disjoint paths on the same branch, never use `git add -A`, `git stash`, `git reset`, `git checkout`, or `git clean`. Stage only explicitly owned paths if staging/commit is authorized.

## 7. Divergence and recovery

On unexpected divergence, rejected lease, branch movement, or unexplained local state:
- stop writes and integration;
- preserve all files and refs;
- capture exact branch names and full SHAs;
- identify local commits, remote commits, staged, unstaged, and untracked content;
- state the smallest reversible reconciliation options;
- request operator authorization before integration or destructive action.

Do not force-push to "make branches match". Do not reset to remote. Do not rebase or merge automatically.

## 8. Audit target

An audit must identify an immutable `target` (typed schema in `references/output-contract.md`): `repository`, `branch`, `base_sha`, `head_sha`, `diff_scope`, and typed `worktree_state`. If the branch or commit changes during audit, stop and re-establish the target. Report whether the audited worktree itself was clean; a commit diff alone does not include uncommitted changes.

## 9. Completion evidence

Report full 40-hex SHAs (or explicit `UNKNOWN` only when permitted by `references/output-contract.md` §3). State upstream status and ahead/behind explicitly. Distinguish:
- commit synchronized;
- remote-tracking refs fetched;
- working tree clean;
- local WIP preserved (`staged`, `unstaged`, `untracked`);
- full working-tree synchronization verified.

These are separate claims and must not be conflated.
