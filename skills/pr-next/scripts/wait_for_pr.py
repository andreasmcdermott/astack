"""Wait in a BB terminal until the pr-next selector finds a candidate."""

import argparse
import os
import shutil
import subprocess
import sys
import time

from select_pr import REPO, select


def wait_for_pr(skipped):
    failures = 0
    next_scan = time.monotonic() + 60
    while True:
        time.sleep(max(0, next_scan - time.monotonic()))
        next_scan = time.monotonic() + 60
        try:
            candidate = select(skipped=skipped)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(error, file=sys.stderr, flush=True)
            failures += 1
            if failures >= 3:
                raise
            continue
        failures = 0
        if candidate:
            return candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--notify-thread", required=True)
    parser.add_argument("--skip", type=int, action="append", default=[])
    args = parser.parse_args()
    bb = shutil.which(os.environ.get("BB_CLI") or "bb")
    if not bb:
        parser.exit(1, "bb CLI unavailable for queue notifications\n")

    print(f"Watching {REPO} for the next eligible PR", flush=True)
    try:
        candidate = wait_for_pr(set(args.skip))
    except (OSError, ValueError, subprocess.SubprocessError):
        message = f"The /pr-next queue watch for {REPO} stopped after three failed scans. Check the watch terminal."
    else:
        message = (
            f"The /pr-next queue watch found {REPO}#{candidate['number']}. "
            "If this search is still wanted, recheck eligibility and offer the usual PR choice. "
            "Wait for the user's acceptance before reviewing."
        )
        if args.skip:
            message += " Skipped in this search: " + ", ".join(map(str, args.skip)) + "."

    subprocess.run([bb, "thread", "tell", args.notify_thread, "--mode", "queue",
                    "--message-file", "-"], input=message, text=True, check=True)


if __name__ == "__main__":
    main()
