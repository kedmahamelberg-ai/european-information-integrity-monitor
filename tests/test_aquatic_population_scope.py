import json
from pathlib import Path
import unittest

from government_copy_contract import copy_fact_issues

SOURCE = ('Canada is removing the Atlantic Walrus (Northwest Atlantic population) and the '
          'Grey Whale (Atlantic population), as these populations are now considered extinct.')


class PopulationScope(unittest.TestCase):
    def test_exact_published_case_and_reviewed_replacement(self):
        path = (Path(__file__).resolve().parents[1] / 'data/government_corrections.d'
                / '2026-12-21-canada-aquatic-populations.json')
        record, = json.loads(path.read_text())
        self.assertTrue(copy_fact_issues(SOURCE, record['copy_before']))
        self.assertFalse(copy_fact_issues(SOURCE, {'english_summary': record['english_summary']}))
        self.assertLessEqual(len(record['english_summary'].split()), 45)

    def test_only_flag_named_species_when_source_limits_extinction(self):
        for field in ('short_english_summary', 'ticker_message', 'english_summary'):
            self.assertTrue(copy_fact_issues(SOURCE, {field: 'Canada considers the Atlantic Walrus extinct.'}))
            self.assertFalse(copy_fact_issues(SOURCE, {field: 'Canada delisted two populations considered extinct.'}))
            self.assertFalse(copy_fact_issues(SOURCE, {field: 'Canada reviewed the Grey Whale population.'}))
            self.assertFalse(copy_fact_issues('An extinct species.', {field: 'The species is extinct.'}))
