# Git Collaboration Model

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

Record and compare:
1. Repository identity and `origin`.
2. Current branch.
3. Full local `HEAD` SHA.
4. Upstream tracking ref, if configured.
5. Remote branch SHA.
6. Ahead/behind counts, when an upstream exists.
7. Staged changes.
8. Unstaged tracked changes.
9. Untracked files and directories.

A clean `git status` does not prove the correct repository or branch. Matching local and remote HEAD does not prove the working tree is clean. Fetch does not transfer uncommitted changes.

## 3. Standard read-only synchronization check

```bash
git status --short
git branch --show-current
git rev-parse HEAD
git remote -v
git fetch origin
git status -sb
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
Examples: `commit`, `push`, force-push, merge, rebase, branch creation/deletion, tag, release, and deploy. Require explicit authorization for the specific operation. A general request to "update the skill" authorizes bounded skill content changes, not unrelated release or merge actions.

## 5. WIP and collision protocol

Before writing to a path:
1. Inspect whether it exists and whether Git tracks it.
2. Inspect staged and unstaged changes.
3. Inspect untracked files/directories.
4. Compare remote content when the same path exists remotely.
5. Preserve the original bytes until reconciliation is complete.

If a remote file would collide with a local untracked file, stop. Do not pull, checkout, clean, stash, overwrite, or stage blindly. If contents are byte-identical, report that as evidence; it does not by itself authorize deletion or replacement. Propose the smallest safe integration sequence and wait when an operation could alter local state.

Never treat an unrelated dirty file as permission to discard it. Keep unrelated WIP outside the scope of the objective.

## 6. Concurrent writer invariant

Only one agent/operator writes to the shared objective branch at a time. Before taking writer ownership:
- obtain the previous writer's completed handoff;
- fetch and inspect the branch;
- verify the exact current HEAD;
- confirm no other writer is active.

The auditor must not edit the audited target. If an audit fix is accepted, transfer writer ownership explicitly and audit the resulting new commit separately.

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

An audit must identify an immutable target: repository, branch, base SHA, head SHA, and diff. If the branch moves during audit, stop and re-establish the target. Report whether the audited worktree itself was clean; a commit diff alone does not include uncommitted changes.

## 9. Completion evidence

Report full SHAs, not only abbreviations. State upstream status and ahead/behind explicitly. Distinguish:
- commit synchronized;
- remote-tracking refs fetched;
- working tree clean;
- local WIP preserved;
- full working-tree synchronization verified.

These are separate claims and must not be conflated.
