import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/monitor_qwen'))
from validation import compare, independent_reference_hold


class ReferenceGateTests(unittest.TestCase):
    def setUp(self):
        text = 'We checked the timetable before taking the train.'
        self.candidate = dict(english=text, source_language='en', status='aligned',
                              segments=[dict(source_text=text, english=text)])
        self.prior = dict(audio_diagnostics=dict(language='en', language_probability=.95),
                          transcript_english=[dict(text=text)])

    def test_agreement_allows_timing_but_cannot_verify_audio_by_itself(self):
        self.assertIsNone(independent_reference_hold(self.candidate, self.prior))
        self.assertEqual(compare(self.candidate, self.prior, {'complete': False}, 5),
                         'speech_coverage_incomplete')
        self.assertEqual(compare(self.candidate, self.prior, {'complete': True, 'speech_seconds': 4}, 5),
                         'validated_local_english')

    def test_independent_language_and_text_holds(self):
        for change, expected in [
            ({'caption_source_language': 'tr'}, 'source_language_requires_review'),
            ({'transcription_language_probability': .59}, 'source_language_requires_review'),
            ({'transcript_english': []}, 'requires_audio_review'),
            ({'transcript_english': [{'text': 'They delivered a shipment to the airport.'}]}, 'requires_audio_review'),
        ]:
            with self.subTest(change=change):
                prior = dict(self.prior, **change)
                self.assertEqual(independent_reference_hold(self.candidate, prior), expected)
                self.assertEqual(compare(self.candidate, prior, {'complete': True, 'speech_seconds': 4}, 5), expected)
