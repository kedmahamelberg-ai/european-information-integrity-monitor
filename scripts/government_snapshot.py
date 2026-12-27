"""Shared size boundary for all reads of the public government checkpoint."""
import json

MAX_SNAPSHOT_BYTES = 64_000_000


def read_bounded_snapshot(response):
    payload = response.read(MAX_SNAPSHOT_BYTES + 1)
    if len(payload) > MAX_SNAPSHOT_BYTES:
        raise ValueError(f'Live government snapshot exceeds {MAX_SNAPSHOT_BYTES} bytes')
    return json.loads(payload)
