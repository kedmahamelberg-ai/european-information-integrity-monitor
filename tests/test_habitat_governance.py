import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class LegacyQuotes(unittest.TestCase):
    def test_exact_viewpoint_preserves_prior_review(self):
        rows = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        for key in ('7f1799689b4fe7a4302a', '7f272c4b0c2822f81438'):
            correction, = [r for r in rows if r['id'] == key]
            pin = correction['nested_quote_followup']
            for public in (False, True):
                summary = correction.get('english_summary', 'Prior summary')
                item = dict(copy.deepcopy(pin['quote_context']), **pin['reviewed_identity'],
                            id=key, classification_status='provisional', source_reviewed=True,
                            english_summary=summary)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([item], [correction], public=public), ([key], []))
                    self.assertIn(item['viewpoints'][0]['evidence_quote'], pin['reviewed_source_text'])
                    self.assertEqual(item['english_summary'], summary)
                    self.assertEqual(item['evidence_quote'], correction['evidence_quote'])
                changes = [dict(human_reviewed=True), dict(evidence_quote='changed')]
                if 'english_summary' in correction:
                    changes.append(dict(english_summary='revised'))
                for change in changes:
                    self.assertEqual(apply_confirmed_corrections([dict(item, **change)], [correction],
                                                                 public=public), ([], [key]))
