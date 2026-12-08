---
name: ship-story
description: >-
  Explicit-only workflow that takes a Shortcut Story from description to a
  review-ready pull request, with independent fresh-context review rounds
  before anyone else sees the PR. Use only when the user invokes /ship-story
  with a Story ID or URL. Add --watch to address incoming PR feedback after
  readiness. Do not select this skill for ordinary implementation, review, or
  PR requests; use tdd, code-review, interrogate, or pr-ready.
disable-model-invocation: true
user-invocable: true
---

# Ship a story

Deliver a PR that other reviewers' agents have little left to find. The implementer's own review is not enough, because it shares the implementer's assumptions. Fresh reviewers who see only the Story and the diff provide the check.

Invoking `/ship-story` authorizes, for this Story only: creating a branch, committing, pushing, opening a draft PR, starting read-only reviewer subagents or bb threads, and marking the PR ready once the gate passes. Merging, commenting on the Story, and changing Story state require separate authorization.

When addressing feedback on this PR, reply and resolve review threads automatically as described in “Respond on GitHub”.

Adding `--watch` authorizes testing and pushing fixes for verified in-scope feedback on this PR after it becomes ready, until merge, closure, or cancellation.

## When the user asks to rebase the PR

A request in this thread to rebase the Story's PR onto the latest `main` authorizes publishing that rebase, including during `--watch`. Proceed without a second confirmation. Use ordinary pushes for routine fixes.

Fetch `main` from the PR's base repository and the PR branch from its head repository. Record the fetched PR head as `old_head` and include its commits in the branch you rebase. Rebase onto the fetched `main`, resolve conflicts, and run the affected checks. Push only to the PR branch using the head repository's remote:

```sh
git push --force-with-lease="refs/heads/$pr_branch:$old_head" "$head_remote" "HEAD:refs/heads/$pr_branch"
```

If the lease fails because another commit landed, fetch and incorporate the new work before retrying the rebase with its new lease. Verify the PR head matches the pushed commit and use that SHA for subsequent checks.

## 1. Load the Story and check the premise

Fetch the raw Story and set up the branch as the Shortcut branch-name instructions in AGENTS.md describe. Save the Story's title, description, and acceptance criteria verbatim to `$TMPDIR/ship-story-<id>/story.md` so every reviewer receives identical intent.

In bb, once you've read the Story, rename the current thread with `bb thread update --self --title "<title>"`. Use a few lowercase keywords you'd scan or search for in the thread list. Pair the broader goal with the detail that distinguishes this Story from related ones. Familiar shorthand is fine. For a Caveman migration, use `caveman app not found` for the shared application-not-found view or `caveman qs tooltip` for the Quick Search date tooltip.

Run [../premise-check/SKILL.md](../premise-check/SKILL.md) before writing code. If the premise is disputed, stop: report the evidence to the user and do not implement, push, or open a PR.

## 2. Implement

Implement with [../tdd/SKILL.md](../tdd/SKILL.md) for behavior changes, including its CI-only rules for the Shortcut backend. Then:

- run the repository's available static checks and `git diff --check`
- re-read the full diff against each acceptance criterion and fix gaps you find
- commit and push following [../pr-ready/SKILL.md](../pr-ready/SKILL.md) staging and description rules, but open the PR as a **draft** so CI runs before review is requested

Record the base and head SHAs.

## 3. Review in independent rounds

Each round starts new reviewers. Never reuse a reviewer from an earlier round, and never give reviewers your conversation, reasoning, handoff notes, or earlier findings. Independence is the point of this step.

Start three read-only reviewers in parallel, one per axis from [../code-review/references/review-axes.md](../code-review/references/review-axes.md):

1. premise validity plus specification and contract fidelity
2. runtime correctness and integration
3. tests and repository-specific defect risks

Run at least one reviewer on a different model family when the environment offers one. In bb, read the `bb-cli` skill and start it as a thread in the current environment. Otherwise use fresh subagents and note in the final report that the panel shared a model.

Give each reviewer this packet and nothing else:

```markdown
Review this change read-only. Do not edit files, commit, or post comments.

Intent: <path to story.md>. The Story may itself be wrong; if the code contradicts it, report that as a finding.
Diff: `git diff <base-sha>...<head-sha>` in <repo path>. Read surrounding code and consumers as needed.
Axis: <axis name>. Read <absolute path to review-axes.md> and go deep on that section. Report severe defects outside the axis too.

Report each finding with: severity (high/medium/low), file:line, concrete failure mode, the input or state that reaches it, why existing tests or guards miss it, and a fix direction. Omit style preferences and speculation without a reachable path. If nothing survives, say "No findings".
```

Also read any CI failures and review comments from people and bots on the draft PR, and treat them as reviewer findings.

## 4. Judge and fix

Use these rules for draft findings, one-off requests to address PR feedback, and `--watch`. Verify the failure against the current head. Compare the triggering behavior with the PR base to see whether the change introduced the bug, made it easier to hit, or worsened its effect.

- Fix gaps in the Story's acceptance criteria and regressions introduced or worsened by the PR. For a worsened bug, address the regression here and track any broader repair separately.
- Generally defer an incidental pre-existing bug. You may also defer a reachable regression when the triggering conditions make it genuinely unlikely or the effect is benign, such as a harmless retry or a brief visual glitch. Weigh the consequence as well as the likelihood. Record the concrete reason for deferral.
- For either kind of bug, a fix is optional when it is trivial, local to the Story's change, and low risk. If it would broaden the PR or risk breaking other behavior, defer it. For a deferred bug worth fixing in a future PR, reuse or create a follow-up Shortcut Story. Include the trigger, impact, and a link to the PR. If filing is unavailable, report the follow-up here.
- For each fix, add a regression test when the tdd seam allows and rerun affected checks. To reject a finding as invalid, cite the guard, invariant, or test that rules out the failure. A reachable issue you choose to defer is still valid. Report other out-of-scope requests to the user.

If a finding you rejected in an earlier round comes back from a new reviewer, rejecting it again requires executable evidence: a test or a run that shows the failure cannot happen.

Push the fixes. The next round reviews the whole updated diff, because fixes can introduce new defects.

### Respond on GitHub

For each actionable PR comment, check the latest conversation and respond where the reviewer raised it. For a top-level comment or review summary, link to the original comment when posting a reply in the PR conversation.

- **Fixed in code.** Once the fix is on the PR branch and verified, resolve the review thread. Reply only if the fix needs explanation. The same rule applies when an earlier commit already fixed the issue. Top-level comments have no resolve action.
- **Tracked in Shortcut.** Reply with the reason for deferring the work and a link to the new or existing Story.
- **Closed without a fix or Story.** Reply with the specific reason. Cite the guard or test that rules out the reported failure, or explain the conditions and impact that make a reachable issue too minor to pursue.

Leave deferred or declined threads open for the reviewer. Resolve a thread covering several requests only when the code addresses them all. On retries, check existing replies and resolution status before acting. Treat your own disposition replies and informational notes as already handled.

## 5. Gate

The gate passes when a round finds no high or medium issue requiring a fix in this PR, every valid finding is fixed or accounted for under “Judge and fix”, and every build, test, and lint check on the head commit has passed.

Some checks start only after a PR leaves draft, such as `pullfrog` and `review-gate`, which waits on `pullfrog`. They stay pending on a draft, so exclude them from the gate. `gh pr checks <pr> --watch` never returns while they are pending. Instead, poll `gh pr checks <pr> --json name,bucket` until every other check has left the `pending` bucket. Any check in the `fail` or `cancel` bucket blocks the gate.

Run at most three rounds. If high or medium findings requiring a fix here remain after round three, or the same class of in-scope regression keeps returning, leave the PR as a draft and report to the user: the fix is likely a design problem, not a matter of more patching.

When the gate passes, rewrite the PR title and body from the final diff using pr-ready's description rules, then mark the PR ready (`gh pr ready <pr>`).

For `--watch`, continue with [the feedback watch](references/feedback-watch.md) after marking the PR ready.

## Completion criterion

Done means: the premise line is recorded, the PR is ready for review, build, test, and lint checks are green on the final head, and the last review round passed the gate. Checks that start only after the PR is ready may still be running at hand-off. Report to the user:

- PR URL and the premise line
- checks that were still pending when the PR was marked ready
- for each round: findings fixed and findings rejected, each with its evidence
- deferred bugs with reasons and follow-up Story links when available, plus other out-of-scope requests
- reviewer model families used, and any check that did not run

A draft PR with a report of remaining findings is a correct stopping state. Marking a PR ready without passing the gate is not.
