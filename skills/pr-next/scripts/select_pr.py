"""Find one reviewable PR, or recheck one PR before publishing."""

import argparse
import json
import subprocess
from datetime import datetime


REPO = "useshortcut/monorepo"
WEBSITE_DIRECTORIES = ("korey-website/", "shortcut-website/")
EXCLUDED_REVIEW_STATES = {"APPROVED", "CHANGES_REQUESTED"}
FIELDS = """
    number title url state isDraft viewerDidAuthor headRefOid reviewDecision changedFiles
    labels(first: 100) { nodes { name } pageInfo { hasNextPage } }
    commits(last: 1) { nodes { commit { oid committedDate } } }
"""
REPOSITORY = 'repository(owner: "useshortcut", name: "monorepo")'
PAGE = "pageInfo { hasNextPage endCursor }"
LIST = f"""
    query($cursor: String) {{
      {REPOSITORY} {{
        pullRequests(states: OPEN, first: 50, after: $cursor,
                     orderBy: {{field: CREATED_AT, direction: ASC}}) {{
          nodes {{ {FIELDS} }} {PAGE}
        }}
      }}
    }}
"""
CHECK = f"""
    query($number: Int!) {{
      {REPOSITORY} {{ pullRequest(number: $number) {{ {FIELDS} }} }}
    }}
"""
OPINIONS = f"""
    query($number: Int!, $cursor: String) {{
      {REPOSITORY} {{
        pullRequest(number: $number) {{
          latestOpinionatedReviews(first: 100, after: $cursor) {{
            nodes {{ state author {{ login }} }} {PAGE}
          }}
        }}
      }}
    }}
"""
REQUESTS = f"""
    query($number: Int!, $cursor: String) {{
      {REPOSITORY} {{
        pullRequest(number: $number) {{
          reviewRequests(first: 100, after: $cursor) {{
            nodes {{ requestedReviewer {{ ... on Bot {{ login }} ... on User {{ login }} }} }} {PAGE}
          }}
        }}
      }}
    }}
"""


def api(*args):
    return json.loads(subprocess.check_output(["gh", "api", "--hostname", "github.com", *args]))


def repository(query, **variables):
    args = ["graphql", "-f", f"query={query}"]
    for name, value in variables.items():
        if value is not None:
            args.extend(["-F" if isinstance(value, int) else "-f", f"{name}={value}"])
    return api(*args)["data"]["repository"]


def nodes(get_connection):
    cursor = None
    while True:
        page = get_connection(cursor)
        yield from page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return
        cursor = page["pageInfo"]["endCursor"]


def candidates(number):
    if number is not None:
        repo = repository(CHECK, number=number)
        if repo["pullRequest"]:
            yield repo["pullRequest"]
        return

    def open_prs(cursor):
        return repository(LIST, cursor=cursor)["pullRequests"]

    yield from nodes(open_prs)


def rest_items(number, resource):
    pages = api("--paginate", "--slurp", f"repos/{REPO}/pulls/{number}/{resource}?per_page=100")
    return [item for page in pages for item in page]


def instant(timestamp):
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def website_only(pr):
    files = rest_items(pr["number"], "files")
    for file in files:
        if not file["filename"].startswith(WEBSITE_DIRECTORIES):
            return False
        if "previous_filename" in file and not file["previous_filename"].startswith(WEBSITE_DIRECTORIES):
            return False
    if len(files) != pr["changedFiles"]:
        raise ValueError(f"Incomplete changed-file list for PR #{pr['number']}.")
    return bool(files)


def is_pullfrog(actor):
    # GraphQL uses the app slug. REST appends the bot suffix.
    return (actor or {}).get("login", "").lower() in {"pullfrog", "pullfrog[bot]"}


def needs_human_review(pr):
    labels = pr["labels"]["nodes"]
    if pr["labels"]["pageInfo"]["hasNextPage"]:
        pages = api("--paginate", "--slurp", f"repos/{REPO}/issues/{pr['number']}/labels?per_page=100")
        labels = [label for page in pages for label in page]
    ratings = {label["name"] for label in labels if label["name"].startswith("risk:")}
    return ratings == {"risk:4"} or ratings == {"risk:5"}


def eligible(pr):
    if pr["state"] != "OPEN" or pr["isDraft"] or pr["viewerDidAuthor"]:
        return False
    if pr["reviewDecision"] == "CHANGES_REQUESTED" or not needs_human_review(pr):
        return False
    number = pr["number"]
    head = pr["commits"]["nodes"][-1]["commit"]
    if head["oid"] != pr["headRefOid"]:
        raise ValueError(f"Inconsistent head for PR #{number}. Rerun selection.")
    cutoff = instant(head["committedDate"])

    def review_nodes(query, field):
        return nodes(lambda cursor: repository(query, number=number, cursor=cursor)["pullRequest"][field])

    pullfrog_approved = False
    for review in review_nodes(OPINIONS, "latestOpinionatedReviews"):
        if review["state"] == "APPROVED" and is_pullfrog(review["author"]):
            pullfrog_approved = True
        elif review["state"] in EXCLUDED_REVIEW_STATES:
            return False
    if pr["reviewDecision"] == "APPROVED" and not pullfrog_approved:
        return False
    if any(is_pullfrog(request["requestedReviewer"]) for request in review_nodes(REQUESTS, "reviewRequests")):
        return False
    reviews = rest_items(number, "reviews")
    pending = {review["id"] for review in reviews if review["state"] == "PENDING"}
    for review in reviews:
        if is_pullfrog(review["user"]):
            if not pullfrog_approved:
                return False
            continue
        submitted = review.get("submitted_at")
        if submitted and review["id"] not in pending and instant(submitted) >= cutoff:
            return False
    for comment in rest_items(number, "comments"):
        if is_pullfrog(comment["user"]):
            if not pullfrog_approved:
                return False
        elif comment["pull_request_review_id"] not in pending and instant(comment["created_at"]) >= cutoff:
            return False
    return not website_only(pr)


def select(number=None, skipped=()):
    for pr in candidates(number):
        if pr["number"] in skipped:
            continue
        if eligible(pr):
            return {"number": pr["number"], "title": pr["title"], "url": pr["url"], "head": pr["headRefOid"]}
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", type=int, metavar="NUMBER")
    mode.add_argument("--skip", type=int, action="append", default=[], metavar="NUMBER",
                      help="Skip this PR during discovery. Repeat for each skipped suggestion.")
    args = parser.parse_args()
    print(json.dumps(select(args.check, set(args.skip))))
