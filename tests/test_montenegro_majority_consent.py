import json
from pathlib import Path
import sys
import unittest
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'scripts'))
from collect_government_news import majority_consent_copy


class MajorityConsent(unittest.TestCase):
    native = 'Vlada je bez održavanja sjednice, na osnovu pribavljene saglasnosti većine članova Vlade, odlučila o:'

    def test_four_reviewed_variants(self):
        rows = json.loads((root/'data/government_corrections.d/2026-12-21-montenegro-majority-consent.json').read_text())
        self.assertEqual(len(rows),4)
        for row in rows:
            text = majority_consent_copy(self.native,row['copy_before']['english_summary'])
            self.assertIn('majority consent',text)
            self.assertNotIn('approved',text)
            self.assertEqual(majority_consent_copy(self.native,text),text)
            self.assertLessEqual(len(row['english_summary'].split()),45)

    def test_preserve_written_and_unrelated_consent(self):
        phrase = 'The government decided by written consent.'
        for native in ('Uredba',self.native+' uz pisanu saglasnost',self.native+' u pismenoj formi'):
            self.assertEqual(majority_consent_copy(native,phrase),phrase)
        text = 'The proposal requires written consent from parents.'
        self.assertEqual(majority_consent_copy(self.native,text),text)
