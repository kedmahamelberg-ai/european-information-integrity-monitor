import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from government_freshness import stamp_collection_cutoffs, choose_public_government_snapshot


class FreshnessTests(unittest.TestCase):
    def test_rebuild_keeps_publication_separate_and_retains_failed_source_cursor(self):
        snapshot = {"as_of": "2026-12-01T07:00:00Z"}
        stamp_collection_cutoffs(snapshot, {"CA": "2026-11-30T14:00:00Z", "MT": "2026-11-29T14:00:00Z"})
        self.assertEqual(snapshot["latest_source_collection_cutoff"], "2026-11-30T14:00:00Z")
        self.assertEqual(snapshot["source_collection_cutoffs"]["MT"], "2026-11-29T14:00:00Z")
        self.assertEqual(snapshot["as_of"], "2026-12-01T07:00:00Z")
        # A stale committed checkpoint cannot roll back a newer public collection.
        stamp_collection_cutoffs(snapshot, {"CA": "2026-11-29T14:00:00Z"})
        self.assertEqual(snapshot["source_collection_cutoffs"]["CA"], "2026-11-30T14:00:00Z")

    def test_no_collection_claim_is_invented_from_publication_time(self):
        snapshot = {"as_of": "2026-12-01T07:00:00Z"}
        stamp_collection_cutoffs(snapshot, {"CA": "invalid", "CN": "2026-11-30T14:00:00"})
        self.assertNotIn("latest_source_collection_cutoff", snapshot)

    def test_legacy_repaired_snapshot_uses_discovery_cutoff_not_repair_time(self):
        snapshot = {"as_of": "2026-12-01T07:00:00Z", "window_end": "2026-11-30T14:00:00Z",
                    "sources": [{"country_code": "CA", "status": "discovered"},
                                {"country_code": "MT", "status": "error"}]}
        stamp_collection_cutoffs(snapshot, {"CA": "2026-10-01T14:00:00Z"})
        self.assertEqual(snapshot["source_collection_cutoffs"], {"CA": "2026-11-30T14:00:00Z"})
        # A classify-only pass has no discovery rows and keeps the saved cursor.
        snapshot.update(window_end="2026-12-01T07:00:00Z", sources=[])
        stamp_collection_cutoffs(snapshot, {})
        self.assertEqual(snapshot["latest_source_collection_cutoff"], "2026-11-30T14:00:00Z")


    def test_site_rebuild_keeps_newer_live_ai_labels_at_equal_record_count(self):
        saved = {"as_of": "2026-12-06T14:00:00Z",
                 "items": [{"id": "one", "ai_announcement": {"status": "excluded"}}]}
        live = {"as_of": "2026-12-06T22:45:00Z",
                "items": [{"id": "one", "ai_announcement": {"status": "included"}}]}
        self.assertIs(choose_public_government_snapshot(saved, live), live)
        self.assertIs(choose_public_government_snapshot(live, saved), live)
        self.assertIs(choose_public_government_snapshot(saved, {**live, "items": []}), saved)
        checkpoint = {"as_of": "2026-12-06T14:00:00Z",
                      "items": [{"id": "one", "classification_status": "provisional",
                                 "ai_announcement_review_version": 1,
                                 "ai_announcement": {"status": "included"}}]}
        edge = {"as_of": "2026-12-06T23:00:00Z",
                "items": [{"id": "one", "classification_status": "provisional",
                           "ai_announcement": {"status": "unverified"}}],
                "sources": [{"country_code": "CA", "status": "discovered"}],
                "review": {"routine_sample_percent": 3}}
        chosen = choose_public_government_snapshot(checkpoint, edge)
        self.assertEqual(chosen["items"], checkpoint["items"])
        self.assertEqual(chosen["sources"], edge["sources"])
        self.assertEqual(chosen["review"]["ai_announcement_archive_remaining"], 0)
        self.assertEqual(chosen["review"]["ai_announcement_unverified"], 0)
        checkpoint["checkpoint_run_id"] = "47712387993"
        edge["review"]["checkpoint_run_id"] = "47709525350"
        self.assertEqual(choose_public_government_snapshot(checkpoint, edge)["items"], checkpoint["items"])
        edge["review"]["checkpoint_run_id"] = "47714014554"
        self.assertIs(choose_public_government_snapshot(checkpoint, edge), edge)


if __name__ == "__main__":
    unittest.main()
