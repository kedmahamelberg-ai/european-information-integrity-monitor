"""Shared size boundary for all reads of the public government checkpoint."""
import json
import time
import urllib.error
import urllib.request

MAX_SNAPSHOT_BYTES = 64_000_000


def read_bounded_snapshot(response):
    payload = response.read(MAX_SNAPSHOT_BYTES + 1)
    if len(payload) > MAX_SNAPSHOT_BYTES:
        raise ValueError(f'Live government snapshot exceeds {MAX_SNAPSHOT_BYTES} bytes')
    return json.loads(payload)


def fetch_public_snapshot(request, *, reader=read_bounded_snapshot, first_timeout=20):
    """Retry a timed-out public GET once. Never downgrade to stale data."""
    if request.get_method() != "GET" or request.data is not None:
        raise ValueError("Expected snapshot GET")
    for attempt, timeout in enumerate((first_timeout, 45)):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return reader(response)
        except (TimeoutError, urllib.error.URLError) as error:
            if (attempt == 1 or isinstance(error, urllib.error.HTTPError)
                    or not isinstance(getattr(error, "reason", error), TimeoutError)):
                raise
            print("Public snapshot timed out. Retrying GET once.")
            time.sleep(2)
