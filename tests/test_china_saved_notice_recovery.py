"""Exact official DOCX bodies must replace their short publication notices."""
import base64
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import collect_government_news as collector
import government_audit_backfill as backfill
from government_reviews import apply_confirmed_corrections


class SavedNoticeRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.fixtures = json.loads((ROOT / "tests/fixtures/china-reviewed-docx-members.json").read_text())
        corrections = json.loads((ROOT / "data/government_corrections.json").read_text())
        self.fixes = {f["id"]: next(c for c in corrections if c["id"] == f["id"]) for f in self.fixtures}

    def test_exact_original_XML_follows_attachment_and_retains_complete_source(self):
        for fixture in self.fixtures:
            xml = zlib.decompress(base64.b64decode(fixture["xml_zlib_base64"]))
            self.assertEqual(hashlib.sha256(xml).hexdigest(), fixture["xml_sha256"])
            # Only the exact publisher XML member is needed by the reader;
            # omit unrelated styles/media from this derived test container.
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                archive.writestr("word/document.xml", xml)
            page = ('<div class="Artical_Content">Please see the attachment for the full text.'
                    '<a href="' + fixture["attachment_url"] + '">Full text</a></div>').encode()
            item = {"id": fixture["id"], "country_code": "CN", "url": fixture["url"], "title": fixture["title"]}
            with patch.object(collector, "fetch", side_effect=[(fixture["url"], page), (fixture["attachment_url"], buffer.getvalue())]) as fetch:
                source = collector.article_text(item)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(item["full_source_url"], fixture["attachment_url"])
            self.assertEqual(source, self.fixes[fixture["id"]]["translation_evidence"]["english_translation"])
            self.assertFalse(collector.ai_reference(source))
            self.assertNotIn("Please see the attachment", source)

    def test_both_saved_source_and_copy_repairs_are_literal_and_idempotent(self):
        for fix in self.fixes.values():
            item = copy.deepcopy(fix["original_notice_record"])
            original_ai = copy.deepcopy(item["ai_announcement"])
            with patch.object(collector, "ask_openai") as provider:
                self.assertEqual(apply_confirmed_corrections([item], [fix]), ([item["id"]], []))
            provider.assert_not_called()
            self.assertTrue(collector.source_contains_quotes(fix["translation_evidence"]["english_translation"], fix))
            self.assertEqual(item["ai_announcement"], original_ai)
            self.assertEqual(item["relevance"], "related")
            self.assertFalse(item["human_reviewed"])
            self.assertLessEqual(len(item["english_summary"].split()), 45)
            self.assertLessEqual(len(item["ticker_message"].split()), 18)
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [fix]), ([item["id"]], []))
            self.assertEqual(before, item)
            self.assertNotIn("artificial_intelligence", item["topics"])
        self.assertEqual(self.fixes["4d98ecc3ced3c78138d4"]["topics"], ["critical_infrastructure", "energy", "civil_protection", "technology_supply_chains"])
        self.assertEqual(self.fixes["f85440fc71bfc6fa9019"]["topics"], ["political_institutions"])

    def test_later_source_signed_reviews_and_unrelated_states_are_not_overwritten(self):
        for fix in self.fixes.values():
            for change in ({"human_reviewed": True}, {"source_text_sha256": "changed"},
                           {"classification_status": "needs_review"}, {"topics": ["water"]}):
                item = {**copy.deepcopy(fix["original_notice_record"]), **change}
                before = copy.deepcopy(item)
                self.assertEqual(apply_confirmed_corrections([item], [fix]), ([], [item["id"]]))
                self.assertEqual(item, before)

    def test_supply_chain_protection_guidance_is_collector_only_and_audit_policy_stays_pinned(self):
        source = 'Improve supply chain connectivity by addressing chokepoints, enhancing resilience and minimizing disruptions.'
        for options in ({}, {'topic_review': True}):
            with patch.dict(os.environ, OPENAI_API_KEY='test'), patch.object(collector.urllib.request, 'urlopen', side_effect=RuntimeError('capture')) as request:
                with self.assertRaisesRegex(RuntimeError, 'capture'):
                    collector.ask_openai(source, **options)
            prompt = json.loads(request.call_args.args[0].data)['input'][0]['content']
            self.assertIn('supply-chain resilience can independently support technology_supply_chains', prompt)
            self.assertIn('Ordinary trade growth or a supply-chain mention alone is insufficient', prompt)
        with patch.dict(os.environ, OPENAI_API_KEY='test'), patch.object(collector.urllib.request, 'urlopen', side_effect=RuntimeError('capture')) as request:
            with self.assertRaisesRegex(RuntimeError, 'capture'):
                collector.ask_openai(source, False, ai_review=True)
        self.assertNotIn('Explicit action to protect supply chains', json.loads(request.call_args.args[0].data)['input'][0]['content'])
        profile = json.loads((ROOT / 'config/government_source_audit_backfill.json').read_text())
        self.assertEqual(backfill.policy_hash(), profile['policy_sha256'])
