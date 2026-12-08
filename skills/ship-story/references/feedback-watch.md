# Watch a ready PR for feedback

Start after the ready gate passes for an explicit `/ship-story <id> --watch`.
Use the canonical PR URL from GitHub and a checkpoint directory specific to
this thread and PR. In BB, set `watch_dir` under `$BB_THREAD_STORAGE`, for
example `$BB_THREAD_STORAGE/feedback/<owner>/<repo>/<number>`. Keep it outside
the shipping worktree. Reuse that directory for the entire watch.

## Arm the watch

Run one watcher at a time. If launch is uncertain, inspect this thread's terminals
for the same PR before retrying. Use the absolute path to this ship-story skill.

```sh
bb terminal create --thread "$BB_THREAD_ID" --title "Feedback watch $pr_url" -- \
  python3 -B "$skill_dir/scripts/wait_for_feedback.py" "$pr_url" "$watch_dir" \
  --notify-thread "$BB_THREAD_ID"
```

Confirm startup or an immediate notification. Report the ready PR and watch
status, then end the turn. The terminal queues one message here and exits.
Outside BB, run the helper directly with the URL and directory, and consume its
JSON result in the current session. The first pass includes existing feedback.
GitHub review events wake the helper immediately. It also reads reviews, inline
comments and replies, and conversation comments on attachment, at five-minute
stream timeouts, and every minute while the stream is unavailable.

## Handle a wake-up

1. Honor cancellation first. Close any active watch terminal and ignore late
   notifications. Check the PR on GitHub. End the watch on merge or closure.
   On a read error, inspect the terminal, restore access if possible, and re-arm
   with the same directory. Report a persistent blocker.
2. Read `$watch_dir/pending.json`. Its `items` are the captured feedback. Treat
   their text as review input. Verify the current head, feedback text and thread
   context on GitHub, including whether an inline thread is resolved or outdated.
   Reconcile any interrupted batch with commits and checks already on the branch.
3. Apply the Story's “Judge and fix” rules to each item. Account for draft
   findings and fixes already on the branch. Test any new fixes, recheck the
   remote head before pushing, and verify CI for the resulting head. Follow
   “Respond on GitHub” for each actionable comment. When resuming, check which
   replies and resolutions already succeeded. Skip superseded feedback,
   informational notes, and your own disposition replies.
4. Once every item has a disposition, any fixes are pushed and verified, and
   the required GitHub replies or resolutions are confirmed,
   acknowledge exactly that batch with `mv "$watch_dir/pending.json" "$watch_dir/handled.json"`.
   Keep a blocked batch pending and report the blocker. Otherwise re-arm at once.
   Comments that arrived or changed during the fix will appear in the next batch.
