"""Request one full site build after a successful saved research refresh.

The workflow_dispatch event is intentional: a chained workflow_run is not a
reliable publication handoff for the hourly refresh, and schedule builds only
refresh camera data. The refresh job fails if this request fails.
"""

from __future__ import annotations

import argparse
import json
import os
from urllib.request import Request, urlopen


def dispatch(repository: str, token: str, video_ids: str, opener=urlopen) -> bool:
    if not video_ids.strip():
        return False
    if not repository or not token:
        raise RuntimeError("GitHub repository and token are required")
    payload = {"ref": "main", "inputs": {"publication_mode": "full"}}
    request = Request(
        f"https://api.github.com/repos/{repository}/actions/workflows/site.yml/dispatches",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "EIIM-research-publication/1.0",
        },
        method="POST",
    )
    with opener(request, timeout=20) as response:
        if response.status != 204:
            raise RuntimeError(f"GitHub site dispatch returned HTTP {response.status}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video-ids", default="")
    args = parser.parse_args()
    if dispatch(os.environ.get("GITHUB_REPOSITORY", ""),
                os.environ.get("GH_TOKEN", ""), args.video_ids):
        print("Requested one full site build for saved research classifications")
    else:
        print("No transcript-eligible IDs changed; site dispatch skipped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
