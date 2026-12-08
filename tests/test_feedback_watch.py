import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILLS = Path(__file__).resolve().parents[1] / "skills"
sys.path.insert(0, str(SKILLS / "ship-story" / "scripts"))
import wait_for_feedback as feedback
import wait_for_update as watch

URL = "https://github.com/owner/repo/pull/12"
OPEN = {"state": "OPEN", "headRefOid": "unchanged"}


def comment(identifier, body, **fields):
    return {"id": identifier, "html_url": f"{URL}#comment-{identifier}", "body": body, **fields}


class FeedbackTest(unittest.TestCase):
    def test_acknowledge_only_the_captured_revisions(self):
        reviews = [[comment(1, "Fix this", state="CHANGES_REQUESTED")]]
        inline = [[comment(1, "Inline defect")], [comment(2, "Reply")]]
        comments = [[comment(1, "See issue")]]
        data = {"pulls/12/reviews": reviews, "pulls/12/comments": inline, "issues/12/comments": comments}

        def github(command, timeout):
            self.assertIn("--paginate", command)
            self.assertIn("--slurp", command)
            return data[command[-1].split("repo/")[1].split("?")[0]]

        with tempfile.TemporaryDirectory() as tmp, patch.object(feedback, "read_state", return_value=OPEN), \
                patch.object(feedback, "read_json", side_effect=github):
            directory = Path(tmp)
            pending = directory / "pending.json"
            self.assertEqual(feedback.check_feedback(URL, directory), OPEN)
            batch = json.loads(pending.read_text())
            self.assertEqual([item["id"] for item in batch["items"]],
                             ["review/1", "inline/1", "inline/2", "comment/1"])

            inline[0][0]["body"] = "Edited while CI was running"
            comments[0].append(comment(2, "Another question"))
            self.assertEqual(feedback.check_feedback(URL, directory), OPEN)
            self.assertEqual(json.loads(pending.read_text()), batch)
            pending.replace(directory / "handled.json")
            self.assertEqual(feedback.check_feedback(URL, directory), OPEN)
            self.assertEqual([item["body"] for item in json.loads(pending.read_text())["items"]],
                             ["Edited while CI was running", "Another question"])
            pending.replace(directory / "handled.json")
            self.assertIsNone(feedback.check_feedback(URL, directory))

    def test_closed_pr_ends_watch_even_with_a_pending_batch(self):
        for state in ["CLOSED", "MERGED"]:
            with tempfile.TemporaryDirectory() as tmp, patch.object(feedback, "read_state", return_value=dict(OPEN, state=state)):
                (Path(tmp) / "pending.json").touch()
                self.assertEqual(feedback.check_feedback(URL, Path(tmp))["state"], state)

    def test_reconcile_after_stream_timeout_or_loss(self):
        for timed_out in [True, False]:
            with patch.object(watch, "listen", return_value=(None, timed_out)), \
                    patch.object(watch.time, "sleep"), contextlib.redirect_stderr(io.StringIO()):
                responses = iter([None, OPEN])
                self.assertEqual(watch.wait_for_change(URL, feedback.EVENTS, "5m", lambda: next(responses)), OPEN)

    def test_feedback_event_queues_one_bb_message_on_unchanged_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            gh = directory / "gh"
            gh.write_text("""#!/bin/sh
case "$1 $2" in
  'pr view') echo '{"state":"OPEN","headRefOid":"unchanged"}' ;;
  'event listen')
    case "$*" in *com.github.pull_request.review.submitted.v1*) ;; *) exit 3 ;; esac
    touch "$FIXTURE/reviewed"
    echo '{"type":"com.github.pull_request.review.submitted.v1"}'
    ;;
  'api --hostname')
    case "$*" in
      *pulls/12/reviews*) if test -f "$FIXTURE/reviewed"; then
        echo '[[{"id":1,"body":"Handle empty lists","html_url":"review","state":"COMMENTED"}]]'
        exit 0
      fi ;;
    esac
    echo '[[]]' ;;
  *) exit 2 ;;
esac
""")
            bb = directory / "bb"
            bb.write_text('#!/bin/sh\necho "$@" >> "$FIXTURE/calls"\ncat >> "$FIXTURE/message"\n')
            for cli in (gh, bb):
                cli.chmod(0o755)
            env = dict(os.environ, PATH=f"{directory}:{os.environ['PATH']}", FIXTURE=tmp, BB_CLI=str(bb))
            subprocess.run([sys.executable, "-B", feedback.__file__, URL, tmp, "--notify-thread", "shipping"],
                           env=env, capture_output=True, check=True, timeout=5)
            self.assertEqual((directory / "calls").read_text().splitlines(),
                             ["thread tell shipping --mode queue --message-file -"])
            self.assertIn("Ship-story feedback watch", (directory / "message").read_text())
            self.assertIn("Handle empty lists", (directory / "pending.json").read_text())

            result = subprocess.run([sys.executable, "-B", watch.__file__, URL, "older"],
                                    env=env, capture_output=True, text=True, check=True, timeout=5)
            self.assertEqual(json.loads(result.stdout), OPEN)
            with patch.object(watch, "read_state", return_value=OPEN):
                self.assertIsNone(watch.changed_state(URL, "unchanged"))
