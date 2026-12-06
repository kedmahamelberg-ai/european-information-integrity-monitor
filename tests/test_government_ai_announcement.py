"""Independent AI-news labels do not change the security taxonomy."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as collector


class AIAnnouncementTests(unittest.TestCase):
    def test_substantive_civilian_ai_is_included_with_literal_evidence(self):
        source = 'The government launched an AI strategy for public services.'
        answer = {'substantive': True, 'evidence_quote': source,
                  'headline': 'Government launches AI strategy',
                  'summary': source}
        with patch.object(collector, 'ask_openai', return_value=answer) as model:
            result = collector.review_ai_announcement(source)
        self.assertEqual(result['status'], 'included')
        self.assertEqual(result['evidence_quote'], source)
        model.assert_called_once_with(source, False, ai_announcement=True)

    def test_invalid_quote_gets_one_source_bound_repair(self):
        source = 'The government launched an AI strategy for public services. It will cover education.'
        invalid = {'substantive': True, 'evidence_quote': 'It will cover education.',
                   'headline': 'Government launches AI strategy', 'summary': source}
        repaired = {**invalid, 'evidence_quote':
                    'The government launched an AI strategy for public services.'}
        with patch.object(collector, 'ask_openai', side_effect=[invalid, repaired]) as model:
            result = collector.review_ai_announcement(source)
        self.assertEqual(result['status'], 'included')
        self.assertEqual(model.call_count, 2)
        self.assertIn('ai_announcement_quote_lacks_ai',
                      model.call_args_list[1].kwargs['validation_note'])

    def test_incidental_reference_is_excluded(self):
        source = 'The minister mentioned AI among several industries.'
        with patch.object(collector, 'ask_openai', return_value={
                'substantive': False, 'evidence_quote': '', 'headline': '', 'summary': ''}):
            self.assertEqual(collector.review_ai_announcement(source)['status'], 'excluded')

    def test_unsupported_claim_is_not_published(self):
        source = 'The government discussed AI education.'
        with patch.object(collector, 'ask_openai', return_value={
                'substantive': True, 'evidence_quote': 'It enacted a binding AI law.',
                'headline': 'Government enacted an AI law',
                'summary': 'The government enacted an AI law.'}):
            with self.assertRaises(collector.ModelOutputError):
                collector.review_ai_announcement(source)

    def test_non_english_source_can_be_screened(self):
        self.assertTrue(collector.ai_reference('中国发布人工智能政策。'))
        self.assertTrue(collector.ai_reference('Il governo presenta una strategia di intelligenza artificiale.'))
        for source in (
            'Ríkisstjórnin fjallar um gervigreind í skólum.',
            'Il-gvern iddiskuta l-intelliġenza artifiċjali fl-edukazzjoni.',
            'Qeveria diskutoi inteligjencën artificiale në arsim.',
            'Der Bund kündigt KI-Workshops an.',
            'Үкімет ЖИ бойынша оқытуды талқылады.',
            'Владата ја разгледа вештачката интелигенција.',
            'El Govern impulsa la intel·ligència artificial.',
        ):
            with self.subTest(source=source):
                self.assertTrue(collector.ai_reference(source))
        self.assertFalse(collector.ai_reference('The government opened a road.'))
        self.assertFalse(collector.ai_reference('The team repaired a kit.'))

    def test_existing_monitor_records_avoid_a_second_full_crawl(self):
        plain = {'title': 'A road opens', 'english_summary': 'A road opened.',
                 'ticker_message': 'Road opened', 'topics': []}
        security_ai = {**plain, 'topics': ['artificial_intelligence']}
        with patch.object(collector, 'article_text') as fetch:
            self.assertEqual(collector.review_saved_ai_announcement(plain)[0]['status'], 'excluded')
            self.assertEqual(collector.review_saved_ai_announcement(security_ai)[0]['status'],
                             'legacy_security_ai')
            fetch.assert_not_called()

    def test_saved_nonsecurity_ai_signal_checks_exact_official_source(self):
        item = {'title': 'Government announces AI strategy', 'topics': [],
                'english_summary': 'The government announced an AI strategy.'}
        source = 'The government launched an AI strategy for public services.'
        answer = {'substantive': True, 'evidence_quote': source,
                  'headline': 'Government launches AI strategy', 'summary': source}
        with patch.object(collector, 'article_text', return_value=source) as fetch, \
                patch.object(collector, 'ask_openai', return_value=answer):
            result, checked = collector.review_saved_ai_announcement(item)
        self.assertTrue(checked)
        self.assertEqual(result['status'], 'included')
        fetch.assert_called_once_with(item)


    def test_retained_evidence_quote_reopens_official_source(self):
        item = {'title': 'Leaders discuss innovation', 'topics': [],
                'english_summary': 'The countries agreed to cooperate on innovation.',
                'evidence_quote': 'The countries will cooperate on artificial intelligence.'}
        source = 'The countries will cooperate on artificial intelligence.'
        answer = {'substantive': True, 'evidence_quote': source,
                  'headline': 'Governments agree on AI cooperation', 'summary': source}
        with patch.object(collector, 'article_text', return_value=source) as fetch, \
                patch.object(collector, 'ask_openai', return_value=answer):
            result, checked = collector.review_saved_ai_announcement(item)
        self.assertTrue(checked)
        self.assertEqual(result['status'], 'included')
        fetch.assert_called_once_with(item)


if __name__ == '__main__':
    unittest.main()
