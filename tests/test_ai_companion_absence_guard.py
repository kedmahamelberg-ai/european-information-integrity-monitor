import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from government_copy_contract import copy_fact_issues


class AiCompanionAbsenceGuardTests(unittest.TestCase):
    def test_release_cannot_claim_no_ai_recipient_from_its_own_excerpt(self):
        source = (
            'The government announced funding for 25 organizations. '
            'The investments will support defence, artificial intelligence, '
            'life sciences and construction.'
        )
        copy = {'short_english_summary':
                'The release lists AI among supported sectors but does not specify '
                'an AI-specific recipient or funding amount.'}
        issues = copy_fact_issues(source, copy)
        self.assertTrue(any(x['field'] == 'short_english_summary' and
                            'recipient' in x['explanation'] for x in issues))

    def test_explicit_source_negation_is_not_rewritten(self):
        source = ('The government announced AI funding but does not specify '
                  'an AI-specific recipient.')
        self.assertEqual(copy_fact_issues(source, {'english_summary': source}), [])

    def test_positive_source_bound_allocation_is_accepted(self):
        source = ('The government announced AI funding. DistillerSR will receive '
                  '$500,000 to commercialize its AI-enabled literature review platform.')
        copy = {'english_summary':
                'Canada awarded $500,000 to commercialize an AI-enabled literature review platform.'}
        self.assertEqual(copy_fact_issues(source, copy), [])


if __name__ == '__main__':
    unittest.main()
