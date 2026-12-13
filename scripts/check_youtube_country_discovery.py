"""Require a recorded YouTube search for every configured country."""

from __future__ import annotations

from eiim.core import weekly_window
from eiim.services import country_search_queries
from eiim.storage import Store


def missing_queries(rows, expected=None):
    expected = expected or country_search_queries()
    seen = {
        row["payload"]["parameters"].get("q")
        for row in rows
        if row.get("payload", {}).get("resource") == "search"
    }
    return sorted(code for code, query in expected.items() if query not in seen)


def main():
    batch = weekly_window()["id"]
    rows = Store().read("search_requests", batch)
    missing = missing_queries(rows)
    if missing:
        raise SystemExit(f"{batch}: missing recorded YouTube searches for: {', '.join(missing)}")
    print(f"{batch}: recorded all {len(country_search_queries())} country/EU discovery searches, including FR")


if __name__ == "__main__":
    main()
