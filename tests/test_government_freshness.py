import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from government_freshness import (stamp_collection_cutoffs, choose_public_government_snapshot,
                                  publication_checkpoint_run)


class FreshnessTests(unittest.TestCase):
    def test_republication_time_cannot_hide_a_newer_saved_content_checkpoint(self):
        saved = {'as_of':'2026-12-06T22:53:25Z','window_end':'2026-12-06T22:53:25Z',
                 'items':[{'id':'one','ai_announcement':{'status':'included'}}]}
        stale = {'as_of':'2026-12-06T23:05:52Z','window_end':'2026-12-06T22:22:12Z',
                 'items':[{'id':'one','ai_announcement':{'status':'unverified'}}]}
        self.assertIs(choose_public_government_snapshot(saved,stale),saved)
        self.assertIs(choose_public_government_snapshot(stale,saved),saved)
        corrected = {**saved,'as_of':'2026-12-06T23:10:00Z'}
        self.assertIs(choose_public_government_snapshot(saved,corrected),corrected)
        self.assertIs(choose_public_government_snapshot(saved,{**stale,'items':[]}),saved)

    def test_publication_uses_exact_completed_main_cache_even_after_late_parity_failure(self):
        repository='owner/monitor';run={'head_branch':'main','repository':{'full_name':repository},
            'head_repository':{'full_name':repository},'path':'.github/workflows/government-news.yml',
            'status':'completed','conclusion':'failure'}
        job={'name':'collect','status':'completed','steps':[{'name':name,'conclusion':'success'} for name in
            ['Collect, translate and classify official government news','Save collection checkpoint','Build public dashboard']]}
        def api(path):return {'jobs':[job]} if '/jobs?' in path else run
        self.assertEqual(publication_checkpoint_run('government-checkpoint-hybrid-v3-main-123',repository,api),123)
        for field,value in [('head_branch','candidate'),('status','in_progress'),('conclusion','cancelled')]:
            changed={**run,field:value}
            with self.assertRaises(ValueError):
                publication_checkpoint_run('government-checkpoint-hybrid-v3-main-123',repository,
                    lambda path: {'jobs':[job]} if '/jobs?' in path else changed)
        for key in ['government-checkpoint-hybrid-v3-branch-123','government-checkpoint-hybrid-v3-main-x']:
            with self.assertRaises(ValueError):publication_checkpoint_run(key,repository,api)
        job['steps'][0]['conclusion']='failure'
        with self.assertRaisesRegex(ValueError,'source work'):
            publication_checkpoint_run('government-checkpoint-hybrid-v3-main-123',repository,api)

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


if __name__ == "__main__":
    unittest.main()
