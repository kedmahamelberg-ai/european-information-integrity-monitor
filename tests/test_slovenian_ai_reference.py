import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as gov


class SlovenianReference(unittest.TestCase):
    def test_phrase_cases(self):
        for phrase in ('umetna inteligenca', 'razvoj umetne inteligence',
                       'o umetni inteligenci', 'z umetno inteligenco'):
            with self.subTest(phrase=phrase):
                self.assertTrue(gov.ai_reference(phrase))
        for unrelated in ('umetne snovi', 'čustvene inteligence', 'umetne inteligencen'):
            self.assertFalse(gov.ai_reference(unrelated))

    def test_recognition_does_not_clear_old_failure_or_allow_invented_quote(self):
        held = {'ai_announcement': {'status': 'unverified',
                'reason': 'ModelOutputError:ai_announcement_quote_lacks_ai'}}
        self.assertTrue(gov.ai_model_review_held(held))
        with self.assertRaisesRegex(gov.ModelOutputError, 'quote_not_in_source'):
            gov.validate_ai_announcement_output('Znanje je ključ do razvoja v času umetne inteligence', {
                'substantive': True, 'evidence_quote': 'Vlada je podprla razvoj umetne inteligence.',
                'headline': 'Government supports AI', 'summary': 'Government supports AI development.'})
