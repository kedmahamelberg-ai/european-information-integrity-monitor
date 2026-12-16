"""Drain saved complete-transcript sources in bounded scheduled refreshes.

The independent hourly government audit wakes this gate. A failed refresh is
held for review; the gate never retries it or reuses already classified IDs.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, time, timezone
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

AMSTERDAM = ZoneInfo("Europe/Amsterdam")
REFRESH = ".github/workflows/comment-refresh.yml"
RESEARCH = {
    REFRESH,
    ".github/workflows/weekly.yml",
    ".github/workflows/classification-review.yml",
    ".github/workflows/site.yml",
    ".github/workflows/government-news.yml",
    ".github/workflows/government-backlog.yml",
    ".github/workflows/government-source-audit.yml",
}
ACTIVE = {"queued", "pending", "in_progress", "waiting", "requested"}


def due_time(now: datetime) -> datetime | None:
    local = now.astimezone(AMSTERDAM)
    if local.weekday() == 6:
        slot = time(19, 17) if local.time() >= time(19, 17) else time(15, 17)
        if local.time() < slot:
            return None
    elif local.weekday() in {0, 1} and local.time() >= time(5, 17):
        # Each completed hourly audit can drain one more bounded set of saved
        # complete transcripts, including Monday's local recovery checkpoint.
        hour = local.hour if local.minute >= 17 else local.hour - 1
        slot = time(hour, 17)
    else:
        return None
    return datetime.combine(local.date(), slot, AMSTERDAM).astimezone(timezone.utc)

def recent_run(runs: list[dict], path: str, since: datetime) -> bool:
    return any(
        run.get("path") == path
        and datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")) >= since
        for run in runs
    )


def research_busy(runs: list[dict]) -> bool:
    return any(run.get("path") in RESEARCH and run.get("status") in ACTIVE for run in runs)


def failed_latest_refresh(runs: list[dict], since: datetime) -> bool:
    refreshes = [
        run for run in runs
        if run.get("path") == REFRESH
        and datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")) >= since
    ]
    if not refreshes:
        return False
    latest = max(refreshes, key=lambda run: run["created_at"])
    return latest.get("status") == "completed" and latest.get("conclusion") != "success"


def github_runs(repository: str, token: str) -> list[dict]:
    if not repository or not token:
        raise RuntimeError("GitHub repository and token are required")
    request = Request(
        f"https://api.github.com/repos/{repository}/actions/runs?per_page=100",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "EIIM-comment-refresh-backstop/1.0",
        },
    )
    with urlopen(request, timeout=20) as response:
        runs = json.load(response).get("workflow_runs")
    if not isinstance(runs, list):
        raise RuntimeError("GitHub run list is invalid")
    return runs


def dispatch(repository: str, token: str, batch: str, ids: list[str]) -> None:
    payload = {"ref": "main", "inputs": {"batch": batch, "video_ids": ",".join(ids)}}
    request = Request(
        f"https://api.github.com/repos/{repository}/actions/workflows/comment-refresh.yml/dispatches",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "EIIM-comment-refresh-backstop/1.0",
        },
        method="POST",
    )
    with urlopen(request, timeout=20) as response:
        if response.status != 204:
            raise RuntimeError(f"GitHub dispatch returned HTTP {response.status}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--due-only", action="store_true")
    args = parser.parse_args()
    due = due_time(datetime.now(timezone.utc))
    if args.due_only:
        print(f"due={str(bool(due)).lower()}")
        return 0
    if due is None:
        print("Comment refresh backstop is not due")
        return 0
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    runs = github_runs(repository, token)
    if recent_run(runs, REFRESH, due) or research_busy(runs):
        print("Refresh already started after due time or research pipeline busy")
        return 0

    from eiim.comment_refresh import comment_refresh_targets
    from eiim.storage import Store

    store = Store()
    batches = store.read("weekly_batches")
    if not batches:
        print("No retained batch; no dispatch")
        return 0
    batch = max(row["id"] for row in batches)
    batch_row = next(row for row in batches if row["id"] == batch)
    collected = datetime.fromisoformat(batch_row["payload"]["collection_timestamp"].replace("Z", "+00:00"))
    age_seconds = (datetime.now(timezone.utc) - collected).total_seconds()
    if age_seconds < 0 or age_seconds > 72 * 60 * 60:
        print(f"{batch}: newest retained batch is outside this week’s due window")
        return 0
    if failed_latest_refresh(runs, collected):
        print("Latest refresh failed; hold for source-reviewed recovery")
        return 0
    eligible, _ = comment_refresh_targets(store, batch, "")
    labeled = {
        row["video_id"] for row in store.read("pipeline_runs", batch)
        if not row.get("purged_at") and row.get("video_id")
        and row["id"].startswith(batch + ":hybrid:")
        and "label" in row["payload"]
    }
    targets = sorted(set(eligible) - labeled)[:20]
    if not targets:
        print(f"{batch}: no new complete-transcript sources awaiting classification")
        return 0
    dispatch(repository, token, batch, targets)
    print(f"{batch}: dispatched {len(targets)} unclassified saved sources: {','.join(targets)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
