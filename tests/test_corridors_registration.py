import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections
from government_topic_contract import TOPIC_GUIDANCE


class CorridorAndQuoteTests(unittest.TestCase):
    def test_scoped_replays(self):
        self.assertNotIn('security mandate to adjacent trade proposals', TOPIC_GUIDANCE)
        self.assertIn('security mandate to adjacent trade proposals',
                      (ROOT / 'scripts/collect_government_news.py').read_text())
        self.assertIn('defence-production financing gaps', TOPIC_GUIDANCE)
        merged = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-30-corridors-registration-shenzhen.json').read_text())
        self.assertEqual(len(pins), 3)
        for pin in pins:
            key = pin['id']
            correction, = [r for r in merged if r['id'] == key]
            for public in (False, True):
                row = dict(pin['reviewed_identity'], id=key, classification_status='provisional',
                           **copy.deepcopy(pin.get('quote_context', pin.get('reviewed_fields_before'))))
                if 'topics' in pin:
                    row.update(relevance='related', related=True, primary_narrative='diplomacy_alliances',
                               secondary_narratives=row['topics'][1:])
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [correction], public=public), ([key], []))
                    if 'topics' in pin:
                        self.assertEqual(row['topics'], ['diplomacy_alliances'])
                        self.assertEqual(row['secondary_narratives'], [])
                        self.assertIn('four security centers', row['short_rationale'])
                    else:
                        for entry in [row] + row['viewpoints']:
                            self.assertIn(entry['evidence_quote'], pin['reviewed_source_text'])
                for change in (dict(human_reviewed=True), dict(title='different source')):
                    self.assertEqual(apply_confirmed_corrections([dict(row, **change)], [correction],
                                                                 public=public), ([], [key]))
