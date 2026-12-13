"""One weekly YouTube sample, even when GitHub's Sunday cron is late.

The independent hourly source-audit dispatch wakes the backstop. Both entry
points check the saved batch and GitHub's weekly runs before doing work. A
failed or partial run is held for review, never blindly retried.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, time, timezone
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from eiim.core import weekly_window
from eiim.storage import Store

AMSTERDAM = ZoneInfo("Europe/Amsterdam")
WORKFLOW = "weekly.yml"


def weekly_runs(repository: str, token: str) -> list[dict]:
    if not repository or not token:
        raise RuntimeError("GitHub repository and token are required for weekly preflight")
    request = Request(
        f"https://api.github.com/repos/{repository}/actions/workflows/{WORKFLOW}/runs?per_page=100",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "EIIM-weekly-collection-gate/1.0",
        },
    )
    with urlopen(request, timeout=20) as response:
        payload = json.load(response)
    runs = payload.get("workflow_runs")
    if not isinstance(runs, list):
        raise RuntimeError("GitHub weekly run list is invalid")
    return runs


def same_week_runs(runs: list[dict], window: dict, current_run: str = "") -> list[dict]:
    start = datetime.fromisoformat(window["end_exclusive"])
    return [
        run for run in runs
        if str(run.get("id")) != current_run
        and run.get("event") in {"schedule", "workflow_dispatch"}
        and datetime.fromisoformat(str(run["created_at"]).replace("Z", "+00:00")) >= start
    ]


def backstop_due(now: datetime, saved: bool, runs: list[dict], window: dict) -> bool:
    local = now.astimezone(AMSTERDAM)
    return (
        local.weekday() == 6 and local.time() >= time(7, 0)
        and not saved and not same_week_runs(runs, window)
    )


def collection_due(saved: bool, runs: list[dict], window: dict,
                   current_run: str, resume_existing: bool = False) -> bool:
    if resume_existing:
        return not any(run.get("status") in {"queued", "pending", "in_progress"}
                       for run in same_week_runs(runs, window, current_run))
    return not saved and not same_week_runs(runs, window, current_run)


def dispatch(repository: str, token: str) -> None:
    request = Request(
        f"https://api.github.com/repos/{repository}/actions/workflows/{WORKFLOW}/dispatches",
        data=json.dumps({"ref": "main"}).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "EIIM-weekly-collection-gate/1.0",
        },
        method="POST",
    )
    with urlopen(request, timeout=20) as response:
        if response.status != 204:
            raise RuntimeError(f"GitHub weekly dispatch returned HTTP {response.status}")


def main() -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--collect", action="store_true")
    mode.add_argument("--backstop", action="store_true")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    window = weekly_window(now)
    saved = bool(Store().read("weekly_batches", window["id"]))
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    runs = weekly_runs(repository, token)
    if args.collect:
        due = collection_due(
            saved, runs, window, os.environ.get("GITHUB_RUN_ID", ""),
            os.environ.get("RESUME_EXISTING") == "true",
        )
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as output:
                output.write(f"collect={str(due).lower()}\n")
        print(f"{window['id']}: " + ("first weekly collection due" if due else "existing weekly run or batch; no automatic retry"))
    elif backstop_due(now, saved, runs, window):
        dispatch(repository, token)
        print(f"{window['id']}: dispatched missing weekly collection")
    else:
        print(f"{window['id']}: weekly collection already started or backstop not due")
    return 0


if __name__ == "__main__":
    sys.exit(main())
