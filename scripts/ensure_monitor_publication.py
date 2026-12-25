"""Request one site-only publish when the latest main revision is unpublished.

The external hourly government clock already drives the source audit and its
saved-classification follow-up. This small, non-model backstop runs after that
follow-up so a delayed or dropped GitHub cron cannot strand reviewed fixes.
"""

import datetime as dt
import json
import os
import sys
import urllib.request


GRACE = dt.timedelta(minutes=10)


def _time(value):
    return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def decide_publication(branch, runs, now, companion_check=None):
    """Return (decision, detail); never retry a failed or active publication."""
    sha = (branch.get("commit") or {}).get("sha")
    commit = ((branch.get("commit") or {}).get("commit") or {})
    committed = ((commit.get("committer") or {}).get("date"))
    if not sha or not committed or not isinstance(runs, list):
        return "hold", "Missing main revision or publication history"
    main_runs = [row for row in runs if row.get("head_branch") == "main"]
    if any(row.get("status") != "completed" for row in main_runs):
        return "wait", "A Monitor site publication is already queued or running"
    decisive_runs = [row for row in main_runs if row.get("conclusion") != "skipped"]
    if not decisive_runs:
        return "hold", "No completed Monitor site publication to compare"
    latest = max(decisive_runs, key=lambda row: row.get("created_at") or "")
    if (latest.get("conclusion") == "cancelled" and latest.get("event") == "push"
            and latest.get("head_sha") == sha and latest.get("created_at") and companion_check):
        companion = companion_check(latest)
        if companion:
            return "current", f"Government run {companion} deployed the same revision"
    if latest.get("conclusion") != "success":
        return "hold", f"Latest Monitor site run {latest.get('id')} needs failure review"
    if latest.get("head_sha") == sha:
        return "current", f"Main revision {sha} already published"
    if now - _time(committed) < GRACE:
        return "wait", "Recent main change may still start its ordinary publication"
    return "dispatch", f"Main revision {sha} has no completed site publication"


def github_request(repo, token, endpoint, payload=None):
    url = f"https://api.github.com/repos/{repo}/{endpoint}"
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "monitor-publication-backstop/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    body = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(url, data=body, headers=headers,
                                     method="POST" if body is not None else "GET")
    with urllib.request.urlopen(request, timeout=20) as response:
        content = response.read(2_000_001)
    if len(content) > 2_000_000:
        raise ValueError(f"Oversized GitHub response for {endpoint}")
    return json.loads(content) if content else None


def confirmed_companion(repo, token, latest):
    """Only a successful deployment from the same push can cover cancellation."""
    sha = latest["head_sha"]
    history = github_request(repo, token,
                             "actions/workflows/government-news.yml/runs?event=push&per_page=10")
    for run in history.get("workflow_runs", []):
        if (run.get("head_branch") != "main" or run.get("head_sha") != sha
                or run.get("event") != "push" or run.get("conclusion") != "success"
                or run.get("status") != "completed" or not run.get("updated_at")
                or _time(run["updated_at"]) < _time(latest["created_at"])):
            continue
        jobs = github_request(repo, token, f"actions/runs/{int(run['id'])}/jobs")
        for job in jobs.get("jobs", []):
            if job.get("name") != "collect" or job.get("conclusion") != "success":
                continue
            if any(step.get("name") == "Deploy updated monitor"
                   and step.get("conclusion") == "success" and step.get("completed_at")
                   and _time(step["completed_at"]) >= _time(latest["created_at"])
                   for step in job.get("steps", [])):
                return run["id"]
    return None


def main():
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GH_TOKEN", "")
    if repo != "kedmahamelberg-ai/european-information-integrity-monitor" or not token:
        raise ValueError("Trusted repository and Actions token are required")
    branch = github_request(repo, token, "branches/main")
    history = github_request(repo, token,
                             "actions/workflows/site.yml/runs?per_page=30")
    decision, detail = decide_publication(
        branch, (history or {}).get("workflow_runs"), dt.datetime.now(dt.timezone.utc),
        companion_check=lambda latest: confirmed_companion(repo, token, latest))
    print(json.dumps({"decision": decision, "detail": detail}))
    if decision == "hold":
        print(f"::error::{detail}")
        return 1
    if decision == "dispatch":
        github_request(repo, token, "actions/workflows/site.yml/dispatches",
                       {"ref": "main", "inputs": {"publication_mode": "government-only"}})
        print("Requested one government-only Monitor publication")
    return 0


if __name__ == "__main__":
    sys.exit(main())
