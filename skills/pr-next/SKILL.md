---
name: pr-next
description: Suggest the next eligible PR in useshortcut/monorepo. After the user accepts, review it, publish the result and watch for new commits by default. Use for /pr-next or a request to take the next PR to review. Direct requests to review a specific PR use the pr skill. A request to list available PRs only calls for discovery.
---

# Review the next PR

Run `python3 <skill-directory>/scripts/select_pr.py` with the user's authenticated GitHub CLI. It returns the oldest eligible PR's number, title, URL and head SHA as JSON, or `null` when the queue is empty. An API error means discovery failed.

The selector only searches `useshortcut/monorepo`. It skips closed PRs, merged PRs, drafts and the viewer's own PRs. Skip a PR when every changed path falls under the top-level `korey-website/` or `shortcut-website/` directories, including changes spread across both. A change elsewhere keeps the PR eligible under the other filters.

Only suggest PRs with a single GitHub risk rating of `risk:4` or `risk:5`. Skip PRs with missing or conflicting risk ratings. Pullfrog-approved PRs rated 1 through 3 can be self-merged. For a qualifying risk rating, PRs without a Pullfrog review request or review activity remain eligible. Once Pullfrog participates, require its current approval. An outstanding request for Pullfrog to review again puts the PR back on hold.

Skip PRs with an outstanding request for changes or a current approval from another reviewer. Also skip PRs when another reviewer has submitted a review or posted an inline comment or reply since the head commit's committer timestamp. Attribute replies to their author, including replies on Pullfrog threads. Pending reviews and ordinary PR conversation comments do not count as published review activity.

Show the linked PR number and title. In BB, use the provider's single-choice question tool (`request_user_input_async` in Codex) to ask “Review PR #<number>?” with two options: “Review this PR” and “Show next PR”. If the provider has no question tool, offer the same choices in chat. Wait for the user's selection or typed reply. For an asynchronous card, end the turn after presenting it. A default selection, dismissal or timeout grants no approval.

On “Show next PR”, add that number to the PRs skipped during this invocation. Rerun the selector with one `--skip NUMBER` per skipped PR and offer the next result with the same choices. Carry those skips through replacement suggestions and background checks. Start each new `/pr-next` invocation with an empty skip list. Only an affirmative reply for the offered PR starts its review.

## When the queue is empty

In BB, when discovery returns `null`, start a thread-scoped terminal with the absolute path to this skill's helper. Include the same `--skip NUMBER` arguments used for discovery. For a list-only request or an explicit request to skip queue polling, report the empty result and finish.

```sh
bb terminal create --thread "$BB_THREAD_ID" --title "pr-next queue" -- \
  python3 "$skill_dir/scripts/wait_for_pr.py" --notify-thread "$BB_THREAD_ID"
```

Keep one running queue watcher per thread. Check the thread's terminals before launching or retrying. Reuse the watcher for the same search and close an obsolete one before starting a fresh search. Confirm startup once, then post in the BB thread: “No PR in useshortcut/monorepo currently meets the review criteria. I’ll check again every minute.” End the agent turn. The terminal runs the selector and stays silent on empty checks.

On a candidate notification, run `--check NUMBER` and offer the usual review/skip card if the PR still qualifies. If it no longer qualifies, resume discovery with this run's skips. On a failure notification, inspect the terminal error. If the user cancels, close the queue terminal and disregard any late notification.

## After the user accepts

When the user accepts a suggestion in BB, rename the current thread to `PR <number>` using the accepted PR's GitHub number. For example, accepting PR #1234 calls for `bb thread update --self --title 'PR 1234'`. Verify the returned title. Apply the same rule when the user accepts a replacement PR.

After acceptance, run the selector with `--check NUMBER` for that PR. If it still qualifies, run `/pr <accepted URL> --watch` in this thread. Omit `--watch` if the user asks for a one-time review or says to skip watching. The user's go-ahead authorizes the initial review and follow-up reviews on that PR, including posting the appropriate verdict below without another prompt. Honor any narrower posting instructions.

Recheck eligibility immediately before the initial submission. If the head moved, review the new changes and recheck. If either initial eligibility check returns `null`, select the next candidate and ask the user to approve that replacement before reviewing it. Submit each review against the reviewed commit using the review API's `commit_id`.

- Submit a **COMMENT** review for verified findings. Follow `pr` for line anchors and duplicate handling. If existing discussion already covers every finding, reference the unresolved discussion briefly in the review body.
- Submit an **APPROVE** review when the review is complete and there are no actionable findings.
- If a material gap prevents a verdict, report the blocker. Once any submission has an uncertain outcome, inspect the viewer's submitted reviews on that SHA before retrying or selecting another PR.

Link the posted review. For a one-time review, finish there. In BB watch mode, follow the `pr` skill's “Watch for new commits” instructions to arm the terminal and end the turn. Its notification resumes the same thread. Follow-up reviews use the watched PR's head and discussion directly. The queue filters apply only to the initial review, since posting it can make the PR ineligible for selection.
