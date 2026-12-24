---
protocol: BILATERAL
version: 2.5.0
status: normative-when-git-applies
---

# Git Collaboration Workflow — Operator + Sequential AI Agents

## 1. Purpose

This reference defines a safe, low-complexity Git workflow for one human operator coordinating two or more AI agents (for example, ChatGPT and Gemini). It is normative whenever BILATERAL work touches a Git repository.

The default is **one objective, one active development branch, one working checkout, one writer at a time**. It is designed for serial handoffs, not a multi-developer organization.

Repository-specific instructions or an explicit operator-approved alternative may override the defaults, subject to safety and authorization requirements.

## 2. Mental model: four Git concepts that must not be confused

- **Branch:** a movable name pointing to a commit. Creating a branch does not create another project folder.
- **Working tree / checkout:** the files visible in the current repository directory, plus the index and uncommitted changes.
- **Worktree:** an additional checkout directory connected to the same Git repository. It is not needed for the default workflow.
- **Remote-tracking ref:** the local record of a remote branch (for example, origin/main). It is refreshed by fetch; it is not the remote itself.

A commit records tracked content. Untracked and uncommitted changes are not shared by pushing or fetching. Two directories can point at the same commit and still contain different working-tree state.

## 3. Default branch strategy

Unless the operator or repository explicitly specifies another workflow:

1. Keep main (or the repository's declared canonical branch) as the consolidated, accepted line.
2. Use one development branch for one coherent objective.
3. Work linearly in the same checkout and branch while that objective is active.
4. Use commits as logical checkpoints, not as a reason to create a new branch for every small step.
5. Finish the objective, perform applicable final validation, and integrate it into the canonical branch only after acceptance and authorization.
6. Start the next objective from the updated canonical branch.

Do not create a parallel branch or worktree merely because a second agent is involved. A branch is not a separate folder. Do not require a pull request by default. Use a PR only when the operator requests one or repository policy requires it.

An existing active objective branch should normally be resumed rather than replaced. Do not create a new branch simply to continue the same objective.

## 4. Single-writer rule and ownership handoff

On a shared branch or checkout, exactly one actor is the active writer at a time:
- OPERATOR
- CHATGPT
- GEMINI
- another explicitly named agent

Other agents may perform read-only inspection and independent analysis. They must not write files, commit, or update the same remote branch while another actor owns write access.

A handoff that transfers write responsibility MUST specify:
- current repository, branch, and full HEAD;
- working-tree state and changed/untracked paths;
- whether the current writer has committed and pushed;
- the next writer;
- permitted actions and prohibited actions;
- required return evidence.

The sender releases ownership explicitly. Once released, the sender must not continue writing until the operator reassigns ownership or a new handoff transfers it back.

If a shared checkout is being edited by an agent and the operator opens the same directory, that is one shared working tree—not two independent workspaces. Coordinate ownership rather than editing concurrently.

Use a worktree or parallel branch only when the operator explicitly requests parallel implementation or a concrete technical constraint makes it necessary. Explain the additional synchronization/merge burden before creating it.

## 5. Mandatory preflight before repository changes

Before any write, branch switch, integration, or commit:
1. Confirm the repository root and remote.
2. Identify the current branch and full HEAD.
3. Inspect tracked, staged, and untracked changes.
4. Fetch the relevant remote.
5. Identify the upstream and compare local/remote divergence.
6. Confirm the objective branch and write owner.
7. Compare the observed state with the handoff state. If it moved, reconcile before writing.

Useful read-only commands:

~~~bash
git rev-parse --show-toplevel
git remote -v
git status --short --branch
git branch --show-current
git log -1 --format="%H %cI %s"
git fetch origin
git status -sb
git branch -vv
~~~

Do not assume origin exists; inspect git remote -v and use the configured remote. The commands above inspect state; git fetch updates remote-tracking references but does not integrate remote commits into the current branch.

## 6. Synchronization protocol

### 6.1 Fetch is not pull

- git fetch origin downloads remote objects and updates remote-tracking refs.
- Fetch does not change the current branch, index, or working-tree files.
- git pull performs fetch and then integrates changes into the current branch.
- git pull --ff-only permits only a fast-forward; it can still update the current branch and working tree.

Use fetch to check synchronization. Do not use pull merely as a status check.

### 6.2 Compare exact state

After fetch, record:
- current branch;
- local full HEAD;
- upstream branch and full upstream HEAD;
- ahead/behind counts;
- tracked and untracked working-tree changes.

If upstream is configured:

~~~bash
git rev-parse HEAD
git rev-parse --abbrev-ref --symbolic-full-name "@{upstream}"
git rev-parse "@{upstream}"
git rev-list --left-right --count "HEAD...@{upstream}"
git status --short
~~~

The two counts are local-ahead, remote-ahead:
- 0 0: local and upstream commits match;
- N 0: local has N commits not on upstream;
- 0 N: local is N commits behind upstream;
- N M: histories diverged; reconcile explicitly.

If no upstream is configured, do not invent one. Inspect git branch -vv, git branch -r, and the remote branch list. Configure tracking only when the intended upstream is unambiguous and the action is authorized.

### 6.3 Safe integration decision

- **Clean + equal:** branch commits are synchronized. Check that both agents also report a clean working tree.
- **Clean + behind only:** integration may be performed with git pull --ff-only only when needed and authorized. Verify branch and upstream again immediately before integration.
- **Local ahead only:** local commits are not on the remote. Do not claim shared synchronization. Push only if authorized.
- **Diverged:** stop before pull, merge, rebase, reset, cherry-pick, or force-push. Inspect the graph and present a reconciliation plan for authorization.
- **Dirty or untracked:** fetch is allowed, but do not pull, switch branches, reset, clean, or hide the changes. Preserve and report the WIP. Do not stash by default.
- **No upstream:** determine the intended remote branch before integration or push.

Never run git reset --hard, git clean, forced checkout, rebase, force-push, or destructive branch deletion to make the state appear synchronized.

## 7. Emergency synchronization check

The following Bash block is a read-only synchronization check apart from the safe remote fetch. Run it in the intended repository in each agent's environment and compare the outputs. Do not assume origin exists. The following example assumes the configured remote is named origin; if the repository uses another remote, replace origin consistently in the command and verification. Check git remote -v first.

~~~bash
git fetch origin

branch="$(git branch --show-current)"
upstream="$(git rev-parse --abbrev-ref --symbolic-full-name "$branch@{upstream}" 2>/dev/null || true)"

echo "===== REPOSITORY ====="
git rev-parse --show-toplevel
git remote get-url origin

echo "===== LOCAL STATE ====="
echo "BRANCH=$branch"
echo "HEAD=$(git rev-parse HEAD)"
git log -1 --format="COMMIT=%H%nDATE=%cI%nSUBJECT=%s"
echo "WORKTREE:"
git status --short

echo "===== REMOTE TRACKING ====="
if [ -n "$upstream" ]; then
  echo "UPSTREAM=$upstream"
  echo "UPSTREAM_HEAD=$(git rev-parse "$upstream")"
  echo "AHEAD_BEHIND (local,remote):"
  git rev-list --left-right --count "HEAD...$upstream"
else
  echo "UPSTREAM=NOT_CONFIGURED"
  git ls-remote --heads origin "refs/heads/$branch"
fi
~~~

Two agents are **commit-synchronized** only when they report the same repository, branch, and full HEAD SHA, and their upstream references agree. They are **working-tree synchronized** only when each also reports a clean tree—or when every uncommitted difference is explicitly compared and transferred.

A fetch cannot transfer uncommitted files. If one agent has local WIP and another has created a remote commit, do not overwrite, reset, or pull blindly. Reconcile the local changes first.

## 8. Branch and objective lifecycle

### Resume an existing objective

Resume the current objective branch when it is the agreed branch. Inspect and reconcile state first. Do not create another branch solely because a new chat or agent is being used.

### Start a new objective

When the previous objective is accepted and the working tree is safe:
1. fetch the canonical remote;
2. verify the canonical branch and its HEAD;
3. integrate only according to the repository's policy and operator authorization;
4. create one new development branch for the new objective;
5. record its base and initial HEAD.

Do not switch away from dirty WIP. Do not assume the canonical branch is named main if repository policy says otherwise.

### Checkpoints and integration

Commit logical, reviewable units when commit authorization exists. Before each commit, inspect staged paths and ensure no unrelated WIP is included. After commit, report full SHA and changed paths. Push when explicitly authorized or when a handoff requires a remote checkpoint and authorization covers it.

Integrate the completed objective into the canonical branch only after acceptance and authorization. Use the merge/rebase strategy required by repository policy or explicitly selected by the operator. Do not assume that a PR is mandatory. Tagging, releasing, or deploying requires separate authorization unless already covered by an explicit bounded delegation.

## 9. Agent-to-agent remote synchronization

When agents use different machines, containers, sessions, or local clones, the remote repository is the exchange point for committed work—not for uncommitted WIP.

For each transfer:
1. The sender fetches and captures the current branch and full HEAD.
2. The sender completes its authorized work.
3. The sender commits and pushes only when authorized and when remote sharing is required.
4. The sender reports the new full HEAD and releases write ownership.
5. The recipient fetches before inspecting or writing.
6. The recipient verifies that the remote branch points to the expected handoff SHA.
7. If the branch has advanced or differs, the recipient stops and reconciles before writing.

If an agent edits through a remote GitHub API, the resulting commit changes the remote branch even though the local checkout is untouched. The local agent must fetch and assess the effect before continuing. A remote commit does not make uncommitted local work safe to overwrite.

Do not have two agents push to the same branch concurrently. Do not let one agent continue writing after releasing ownership.

## 10. Work preservation and prohibited shortcuts

- Never discard, overwrite, or silently relocate tracked or untracked WIP.
- Never auto-stash, reset, clean, rebase, force-push, or delete a branch as a convenience.
- Never switch branches when dirty state could be displaced or become ambiguous.
- Never claim a clean tree without checking both tracked and untracked files.
- Never stage the entire repository by default; review the exact staged paths.
- Never include secrets, tokens, private keys, or credential-bearing remote URLs in handoffs.
- Never mistake a successful fetch for a successful integration.
- Never mistake a remote HEAD for the local HEAD.

## 11. Minimal Git report

For routine handoffs, report only:
- repository and remote;
- branch and base;
- full local HEAD and upstream HEAD;
- ahead/behind;
- clean/dirty/not-inspected state and changed paths;
- current writer and whether ownership was released;
- commit/push/merge status;
- any divergence or blocker.

Keep the handoff focused. Do not turn Git status reporting into a long tutorial unless the operator asks for one.
