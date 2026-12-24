---
protocol: BILATERAL 2.5.0
schema: "2.1"
artifact: illustrative-three-party-git-cycle
status: non-normative-example
---

# Illustrative Three-Party Git Cycle

This example shows a human operator coordinating two agents sequentially. It is illustrative, not live repository state or authorization.

## 1. Operator assigns the objective to ChatGPT

The operator defines the objective and permits read-only inspection plus a proposal. ChatGPT inspects the repository and reports the active branch, full HEAD, upstream divergence, WIP, and relevant files. No write permission is implied.

## 2. ChatGPT hands off to Gemini

ChatGPT produces a self-contained handoff with:
- the repository and exact branch;
- full current HEAD and upstream HEAD;
- the inspected paths and evidence;
- approved objective, scope, exclusions, and acceptance criteria;
- requested independent review or implementation;
- explicit authorization;
- the writer ownership state.

If Gemini is to implement, ChatGPT releases write ownership. ChatGPT must not continue writing to the shared branch while Gemini owns it.

## 3. Gemini verifies before writing

Gemini fetches the remote and compares its local branch and full HEAD to the handoff. It inspects the working tree and confirms that the expected files and commits are present.

If the branch, HEAD, upstream, or WIP state differs materially, Gemini stops and reports the mismatch. It does not reset, clean, rebase, switch branches, or overwrite local changes to imitate the handoff.

## 4. Gemini completes the authorized unit

Gemini works linearly in the same objective branch. It makes only the changes within scope, validates at the end of the coherent unit, and reports:
- changed paths;
- checks actually run and their results;
- commit SHA, if commit was authorized;
- remote branch SHA, if push was authorized and completed;
- remaining WIP and limitations.

If it has not been authorized to commit or push, it returns the local result and does not imply that ChatGPT can see uncommitted files.

## 5. Gemini returns and releases write ownership

The return uses bilateral_return and identifies the original handoff through in_response_to. It reports the new repository state and explicitly releases write ownership.

After release, Gemini makes no further writes to that branch until ownership is reassigned.

## 6. ChatGPT fetches and adjudicates

ChatGPT fetches the remote before relying on Gemini's pushed changes. It verifies the expected commit SHA and inspects the returned diff/evidence. It adjudicates material findings and sends the next handoff only if more work is justified.

A remote push shares commits, not uncommitted WIP. If Gemini did not push, the operator must transfer the patch or use the same shared checkout; a fetch alone cannot reveal those local changes.

## 7. Operator decides integration

When the objective is accepted and final validation is complete, the operator authorizes integration into the canonical branch. A pull request is not mandatory unless requested or required by repository policy. Release, tagging, and deployment remain separate actions requiring authorization.

## Invariant

At no point do ChatGPT and Gemini write concurrently to the same working branch. The operator remains the decision authority and may pause, reassign, or close the objective at any time.
