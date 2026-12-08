"""Wait for new or edited PR feedback and save one batch for the shipping thread."""

import argparse
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pr" / "scripts"))
from wait_for_update import read_json, read_state, run_watch

EVENTS = "com.github.pull_request.review.submitted.v1,com.github.pull_request.state.changed.v1"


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


def load_batch(path, url):
    batch = json.loads(path.read_text())
    if batch["url"] != url:
        raise ValueError(f"{path} belongs to another PR")
    return batch


def check_feedback(url, directory):
    pr = read_state(url)
    if pr["state"] != "OPEN":
        return pr

    pending = directory / "pending.json"
    if pending.exists():
        load_batch(pending, url)
        return pr  # Resume an interrupted handoff before sampling another batch.

    handled = directory / "handled.json"
    previous = load_batch(handled, url)["versions"] if handled.exists() else {}
    versions = previous.copy()
    items = []
    for key, revision, item in feedback_items(url):
        if previous.get(key) != revision:
            versions[key] = revision
            items.append(item)
    if items:
        batch = {"url": url, "versions": versions, "items": items}
        temporary = directory / "pending.tmp"
        temporary.write_text(json.dumps(batch, ensure_ascii=False))
        temporary.replace(pending)
        return pr


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="canonical GitHub PR URL")
    parser.add_argument("directory", type=Path, help="checkpoint directory for this thread and PR")
    parser.add_argument("--notify-thread")
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        directory = args.directory.resolve()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        procedure = Path(__file__).resolve().parents[1] / "references" / "feedback-watch.md"
        # A bounded listen reconciles ordinary comments even on a healthy, idle stream.
        run_watch(
            args.url, args.notify_thread, EVENTS, "5m",
            lambda: check_feedback(args.url, directory),
            f"Ship-story feedback watch for {args.url}",
            f"Check the current PR and watch instructions in this thread. "
            f"Use {procedure} and checkpoint directory {directory}.",
        )
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
