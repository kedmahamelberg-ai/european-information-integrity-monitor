import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class ChinaBriefEvidence(unittest.TestCase):
    def test_literal_and_stale(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-briefs.json').read_text())
        pins.extend(json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-diplomacy.json').read_text()))
        pins.extend(json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-trade.json').read_text()))
        pins.extend(json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-november.json').read_text()))
        pins.extend(json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-protocol.json').read_text()))
        pins.extend(json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-fall.json').read_text()))
        pins.extend(json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-exchanges.json').read_text()))
        pins.extend(json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-djibouti.json').read_text()))
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        for p in pins:
            original = dict(copy.deepcopy(p['quote_context']), **p['reviewed_identity'],
                            id=p['id'], classification_status='provisional',
                            source_reviewed=bool(p.get('legacy_viewpoint_quote')))
            original.update(p.get('speaker_copy_before', {}))
            if 'speaker_copy_before' in p:
                stale = dict(original, english_summary='New review')
                self.assertEqual(apply_confirmed_corrections([stale], reviews), ([], [p['id']]))
            self.assertFalse(source_contains_quotes(p['reviewed_source_text'], original))
            for public in (True, False):
                row = copy.deepcopy(original)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], reviews, public=public),
                                     ([p['id']], []))
                    self.assertEqual(row['evidence_quote'], p['quote_edits']['evidence_quote'])
                    for i, v in enumerate(row['viewpoints']):
                        expected = p['quote_edits'].get(f'viewpoints[{i}].evidence_quote',
                                                        p['quote_context']['viewpoints'][i]['evidence_quote'])
                        self.assertEqual(v['evidence_quote'], expected)
                    if p['id'] == '63fc7c438f00a636dc29':
                        self.assertIn('one-China principle', row['english_summary'])
                        self.assertTrue(row['ticker_message'].startswith('Wang Yi offers'))
                    elif 'speaker_copy_before' in p:
                        self.assertIn('Wang Yi co-chaired', row['english_summary'])
                        self.assertTrue(row['ticker_message'].startswith('Wang Wentao urges'))
                    self.assertTrue(source_contains_quotes(p['reviewed_source_text'], row))
                for change in (dict(human_reviewed=True), dict(evidence_quote='Changed'),
                               dict(source_revision_pending=True), dict(viewpoints=[])):
                    row = dict(original, **change)
                    before = copy.deepcopy(row)
                    self.assertEqual(apply_confirmed_corrections([row], reviews, public=public),
                                     ([], [p['id']]))
                    self.assertEqual(row, before)

