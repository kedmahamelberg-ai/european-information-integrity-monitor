import copy
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections

DATA = Path(__file__).resolve().parents[1] / 'data'


class LegacyExcerpts(unittest.TestCase):
    def test_exact_source_and_safe_replay(self):
        rows = {r['id']: r for r in json.loads((DATA / 'government_state.json').read_text())['items']}
        corrections = load_confirmed_corrections(DATA / 'government_corrections.json')
        for ident in ('89873a257433bba4655c','86d6d37ed232fedce144','8947eca3bc288b517eac'):
            step = next(c for c in corrections if c['id'] == ident)
            row = copy.deepcopy(rows[ident])
            original = copy.deepcopy(row)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                source = step['literal_excerpt_followup']['reviewed_source_text']
                for entry in [row, *row['viewpoints']]:
                    self.assertIn(entry['evidence_quote'], source)
                for key in ('topics','ai_announcement','human_reviewed','english_summary'):
                    self.assertEqual(row.get(key), original.get(key))
            for change in (dict(human_reviewed=True),dict(evidence_quote='Later edit'),dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
            altered = copy.deepcopy(step)
            altered['literal_excerpt_followup']['reviewed_source_text'] += 'x'
            self.assertEqual(apply_confirmed_corrections([original],[altered]), ([],[ident]))
