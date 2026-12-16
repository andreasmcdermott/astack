"""Wait for a PR push, discussion change or closure. Print its current state as JSON."""

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

EVENTS = ("com.github.pull_request.head.changed.v1,com.github.pull_request.state.changed.v1,"
          "com.github.pull_request.review.submitted.v1")


def read_json(command, timeout=45):
    # gh prints a polling hint on stderr even after a successful read.
    for attempt in range(3):
        try:
            result = subprocess.run(
                command,
                capture_output=True, text=True, check=True, timeout=timeout,
            )
            return json.loads(result.stdout)
        except (subprocess.SubprocessError, ValueError) as error:
            print(getattr(error, "stderr", None) or str(error), file=sys.stderr, flush=True)
            if attempt == 2:
                raise
            time.sleep(30 * (attempt + 1))


def read_state(url):
    pr = read_json(["gh", "pr", "view", url, "--json", "state,headRefOid"])
    if pr["state"] in ("CLOSED", "MERGED"):
        return pr
    if pr["state"] != "OPEN" or not pr.get("headRefOid"):
        raise ValueError("GitHub returned an incomplete PR state")
    return pr


def feedback_items(url):
    resource = urlsplit(url)
    owner, repo, _, number = resource.path.strip("/").split("/")
    endpoints = {
        "review": f"pulls/{number}/reviews",
        "inline": f"pulls/{number}/comments",
        "comment": f"issues/{number}/comments",
    }
    for kind, endpoint in endpoints.items():
        pages = read_json([
            "gh", "api", "--hostname", resource.hostname, "--paginate", "--slurp",
            f"repos/{owner}/{repo}/{endpoint}?per_page=100",
        ], timeout=180)
        for page in pages:
            for item in page:
                body = item.get("body") or ""
                state = item.get("state", "")
                if kind == "review" and (state in {"PENDING", "DISMISSED"}
                                         or (not body.strip() and state != "CHANGES_REQUESTED")):
                    continue
                key = f"{kind}/{item['id']}"
                revision = hashlib.sha256(json.dumps([body, state]).encode()).hexdigest()
                yield key, revision, {"id": key, "url": item["html_url"], "body": body, "state": state}


def discussion_snapshot(url):
    versions = {key: revision for key, revision, _ in feedback_items(url)}
    return hashlib.sha256(json.dumps(versions, sort_keys=True).encode()).hexdigest()


def make_check(url, reviewed_sha, reviewed_discussion=None):
    def check():
        nonlocal reviewed_discussion
        pr = read_state(url)
        if pr["state"] != "OPEN" or pr["headRefOid"] != reviewed_sha:
            return pr
        current = discussion_snapshot(url)
        if reviewed_discussion is None:
            # Older callers only supply the SHA. Watch from the first read.
            reviewed_discussion = current
        elif current != reviewed_discussion:
            return pr

    return check


def listen(url, events, timeout, check):
    command = [
        "gh", "event", "listen", "--resource", url, "--event", events,
        "--follow", "--timeout", timeout,
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True) as stream:
        try:
            for line in stream.stdout:
                # gh emits an attachment notice on initial connection and reconnect.
                if line.startswith(("Listening for events", "{")):
                    pr = check()
                    if pr:
                        return pr, False
            return None, stream.wait() == 8  # Normal --timeout expiration.
        finally:
            if stream.poll() is None:
                stream.terminate()


def wait_for_change(url, events, timeout, check):
    retry_stream_at = 0
    while True:
        pr = check()
        if pr:
            return pr
        if time.monotonic() >= retry_stream_at:
            pr, timed_out = listen(url, events, timeout, check)
            if pr:
                return pr
            if timed_out:
                continue
            print("Event stream unavailable. Polling every 60 seconds.", file=sys.stderr,
                  flush=True)
            retry_stream_at = time.monotonic() + 3600
            continue
        time.sleep(60)


def run_watch(url, thread, events, timeout, check, description, instructions):
    if not thread:
        print(json.dumps(wait_for_change(url, events, timeout, check)), flush=True)
        return
    bb = shutil.which(os.environ.get("BB_CLI") or "bb")
    if not bb:
        raise OSError("bb CLI unavailable for watch notifications")
    print(f"Watching {description}", flush=True)
    try:
        pr = wait_for_change(url, events, timeout, check)
        message = f"{description}: {pr['state']} at {pr['headRefOid']}. {instructions}"
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr, flush=True)
        message = f"{description} stopped on a read error. Check GitHub access and the watch terminal."
    # Queue once so a change during the review handoff waits for that turn to finish.
    subprocess.run([bb, "thread", "tell", thread, "--mode", "queue",
                    "--message-file", "-"], input=message, text=True, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("reviewed_sha", nargs="?")
    parser.add_argument("--snapshot", action="store_true", help="print the discussion digest and exit")
    parser.add_argument("--reviewed-discussion", help="digest captured before reading the discussion")
    parser.add_argument("--notify-thread", metavar="THREAD_ID")
    args = parser.parse_args()
    if args.snapshot and (args.reviewed_sha or args.reviewed_discussion or args.notify_thread):
        parser.error("--snapshot takes only the PR URL")
    if not args.snapshot and not args.reviewed_sha:
        parser.error("provide the reviewed SHA or --snapshot")
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        if args.snapshot:
            print(discussion_snapshot(args.url))
            sys.exit(0)
        # Ordinary comments have no stream event. Reconcile even on an idle stream.
        run_watch(
            args.url, args.notify_thread, EVENTS, "5m",
            make_check(args.url, args.reviewed_sha, args.reviewed_discussion),
            f"PR watch for {args.url}, last reviewed {args.reviewed_sha}",
            "Recheck discussion even on the same SHA. Honor the thread's latest watch and posting instructions. "
            f"For the watch procedure use {Path(__file__).resolve().parents[1] / 'SKILL.md'}.",
        )
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
