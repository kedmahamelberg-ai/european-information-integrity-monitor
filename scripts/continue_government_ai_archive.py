"""Continue a checkpointed full-archive AI review after a successful publication."""
import json
import os
from pathlib import Path
import urllib.request


def continuation_needed(snapshot):
    review = snapshot.get('review') or {}
    return (review.get('ai_announcement_archive_unattempted', 0) > 0
            and review.get('ai_announcement_reviewed_this_run', 0) > 0)


def main():
    snapshot = json.loads(Path('build/government-data.json').read_text())
    if not continuation_needed(snapshot):
        print('AI archive continuation not needed or no progress made')
        return
    repository = os.environ['GITHUB_REPOSITORY']
    request = urllib.request.Request(
        f'https://api.github.com/repos/{repository}/actions/workflows/government-news.yml/dispatches',
        data=json.dumps({'ref': 'main', 'inputs': {'classify_only': 'true'}}).encode(),
        headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                 'Accept': 'application/vnd.github+json',
                 'Content-Type': 'application/json'},
        method='POST')
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 204:
            raise RuntimeError('AI archive continuation dispatch was not accepted')
    print('Dispatched the next saved AI archive review tranche')


if __name__ == '__main__':
    main()
