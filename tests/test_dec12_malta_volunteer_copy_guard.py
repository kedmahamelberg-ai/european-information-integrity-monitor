"""Pin a source-reviewed Malta summary fusion and its publication guard."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class MaltaVolunteerCopyGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.row = json.loads((ROOT / 'data/government_corrections.d' /
            '2026-12-12-malta-volunteer-awards-summary.json').read_text())[0]
        cls.source = (ROOT / 'tests/fixtures/dec12-malta-volunteer-awards-source.txt').read_text()

    def item(self):
        row = self.row
        item = {**row['reviewed_identity'], 'id': row['id'],
                'country_code': 'MT', 'classification_status': 'provisional',
                'english_summary': row['copy_before']['english_summary'],
                'topics': [], 'ai_announcement': {'status': 'excluded',
                    'reason': 'no_explicit_ai_reference'}}
        self.assertEqual(source_evidence_fingerprint(item),
                         row['source_evidence_fingerprint'])
        return item

    def test_original_supports_copy_and_review_fingerprint(self):
        self.assertEqual(hashlib.sha256(self.source.encode()).hexdigest(),
                         self.row['reviewed_current_source_sha256'])
        for phrase in ('79 nominazzjoni', 'seba’ premjijiet',
                       'Adrianne Mercieca', 'ACICA', 'aktar minn 150 minuri'):
            self.assertIn(phrase, self.source)
        self.assertLessEqual(len(self.row['english_summary'].split()), 45)

    def test_joined_article_year_is_held_without_raising_a_topic(self):
        old = self.row['copy_before']['english_summary']
        self.assertIn('bythe2025VOPSscheme', old)
        self.assertTrue(unsupported_copy_artifacts(self.source,
                        {'english_summary': old}))
        self.assertFalse(unsupported_copy_artifacts(self.source,
                         {'english_summary': self.row['english_summary']}))

    def test_exact_copy_repair_in_private_and_public_records(self):
        for public in (False, True):
            item = self.item()
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.row], public=public),
                             ([item['id']], []))
            self.assertEqual(item['english_summary'], self.row['english_summary'])
            self.assertEqual(item['topics'], before['topics'])
            self.assertEqual(item['ai_announcement'], before['ai_announcement'])
            altered = self.item()
            altered['english_summary'] = 'A later reviewed summary.'
            self.assertEqual(apply_confirmed_corrections([altered], [self.row], public=public),
                             ([], [altered['id']]))


if __name__ == '__main__':
    unittest.main()
