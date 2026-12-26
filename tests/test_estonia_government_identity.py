from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as collector
import government_coverage as coverage
from government_source_identities import EE_RSS_IDS, STABLE_IDS, URL_ALIASES


class EstoniaIdentityTests(unittest.TestCase):
    def entry(self, slug, guid='45101'):
        xml = f"""<rss><channel><item><title>Session</title>
            <link>https://valitsus.ee/uudised/{slug}</link>
            <guid>{guid} at https://www.valitsus.ee/</guid></item></channel></rss>"""
        return collector.parse_feed(xml, 'https://valitsus.ee', {'iso2': 'EE', 'name': 'Estonia'})[0]

    def test_rename_after_existing_url_learns_guid(self):
        old = dict(self.entry('a'), id='stable', human_reviewed=True)
        del old['estonia_rss_id']
        coverage.register_aliases(old, self.entry('a'))
        index = coverage.index_records([old])
        new = self.entry('b')
        self.assertIs(coverage.match_record(new, index), old)
        coverage.register_aliases(old, new)
        self.assertEqual(old['source_aliases'], [new['url']])
        self.assertTrue(old['human_reviewed'])
        self.assertEqual(old['id'], 'stable')
        self.assertTrue(coverage.duplicate_publisher_identities([old, dict(new, id='second')]))

    def test_conflict_and_untrusted_guids(self):
        index = coverage.index_records([self.entry('a')])
        with self.assertRaises(RuntimeError):
            coverage.match_record(self.entry('a', '45102'), index)
        for other in (self.entry('b', '45102'), self.entry('b', 'bad'),
                      dict(self.entry('b'), url='https://example.org/uudised/b')):
            self.assertIsNone(coverage.match_record(other, index))

    def test_verified_pairs_preserve_first_id_and_prefer_current_copy(self):
        self.assertEqual(len(EE_RSS_IDS), 2)
        for current, guid in EE_RSS_IDS.items():
            previous = next(url for url, target in URL_ALIASES.items() if target == current)
            old = dict(country_code='EE', url=previous, title='old', classification_status='provisional')
            new = dict(old, url=current, title='new')
            for pair in ([old, new], [new, old]):
                merged = collector.canonical_government_items(pair)
                self.assertEqual(list(merged), [STABLE_IDS[current]])
                item = merged[STABLE_IDS[current]]
                self.assertEqual((item['url'], item['title'], item['estonia_rss_id']), (current, 'new', guid))
                self.assertEqual(item['source_aliases'], [previous])
                self.assertEqual(collector.canonical_government_items(merged.values()), merged)
                old['human_reviewed'] = True
                self.assertEqual(collector.canonical_government_items(pair)[STABLE_IDS[current]]['title'], 'old')
                del old['human_reviewed']
