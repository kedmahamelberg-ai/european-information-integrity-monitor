"""Require a recorded YouTube search for every configured country."""

from __future__ import annotations

from eiim.core import weekly_window
from eiim.services import country_search_queries
from eiim.storage import Store


def missing_queries(recorded_queries, expected=None):
    expected = expected or country_search_queries()
    seen = set(recorded_queries)
    return sorted(code for code, query in expected.items() if query not in seen)


def main():
    batch = weekly_window()["id"]
    # The full response envelopes can exceed PostgREST's statement timeout.
    # Read only the saved query strings from a service-role-only projection.
    recorded = Store().rpc("eiim_recorded_youtube_queries", {"p_batch": batch})
    if not isinstance(recorded, list) or not all(isinstance(q, str) for q in recorded):
        raise SystemExit(f"{batch}: invalid saved YouTube search projection")
    missing = missing_queries(recorded)
    if missing:
        raise SystemExit(f"{batch}: missing recorded YouTube searches for: {', '.join(missing)}")
    print(f"{batch}: recorded all {len(country_search_queries())} country/EU discovery searches, including FR")


if __name__ == "__main__":
    main()
