from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as collector
from government_source_identities import GB_FEIJOO_PREVIOUS, GB_FEIJOO_CURRENT
from government_coverage import index_records, match_record, register_aliases
from government_copy_contract import copy_fact_issues


class GovUkRenames(unittest.TestCase):
    def test_publisher_matches_across_rename(self):
        ident = '0d3db6b8-a0dd-491e-8003-a5911f1fe68f'
        parser = collector.GovUkMetadata()
        parser.feed(f'<meta content="{ident}" name="govuk:content-id">')
        original = dict(country_code='GB', url='https://www.gov.uk/government/news/old', id='original')
        register_aliases(original, dict(original, govuk_content_id=parser.ids.pop()))
        index = index_records([original])
        renamed = dict(original, url='https://www.gov.uk/government/news/new')
        self.assertIs(match_record(renamed, index), original)
        for different in (dict(renamed, govuk_content_id='invalid'), dict(renamed, url='https://example.org')):
            self.assertIsNone(match_record(different, index))
        with self.assertRaises(RuntimeError):
            match_record(dict(original, govuk_content_id='a' * 8 + ident[8:]), index)

    def test_verified_rename_retains_original_id(self):
        old = dict(country_code='GB', url=GB_FEIJOO_PREVIOUS, title='old', classification_status='provisional')
        new = dict(old, url=GB_FEIJOO_CURRENT, title='new')
        for pair in ([old, new], [new, old]):
            result = collector.canonical_government_items(pair)
            self.assertEqual(list(result), ['3027d8461b0761cb0015'])
            item = next(iter(result.values()))
            self.assertEqual(item['title'], 'new')
            self.assertEqual(item['source_aliases'], [GB_FEIJOO_PREVIOUS])
            self.assertEqual(collector.canonical_government_items(result.values()), result)

    def test_unilateral_position(self):
        source = 'He reiterated the UK position and underlined the importance of upholding the UK-EU agreement on Gibraltar.'
        claim = 'They agreed to maintain pressure on Putin and uphold the UK-EU agreement on Gibraltar.'
        self.assertTrue(copy_fact_issues(source, dict(english_summary=claim)))
        self.assertFalse(copy_fact_issues(source + ' ' + claim, dict(english_summary=claim)))
        self.assertFalse(copy_fact_issues(source, dict(english_summary=source)))
