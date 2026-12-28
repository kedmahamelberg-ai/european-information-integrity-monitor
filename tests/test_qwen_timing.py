import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/monitor_qwen'))
from timing import inspect, reconcile


class TimingTests(unittest.TestCase):
    def setUp(self):
        self.words = [dict(text='more', start=.2, end=.2), dict(text='time', start=.4, end=.7)]
        self.parts = [dict(source_text='More time.', word_count=2)]
        self.candidate = dict(words=self.words, segments=self.parts)
        self.witness = [dict(text='More', start=.12, end=.39, probability=.95),
                        dict(text='time.', start=.40, end=.72, probability=.98)]
        self.regions = [dict(start=.15, end=.72)]

    def test_exact_words_can_supply_measured_intervals(self):
        self.assertEqual(inspect(self.words, self.regions, 1)[0], 'invalid_word_timestamps')
        self.assertTrue(reconcile(self.candidate, self.witness, self.regions, 1)['complete'])
        self.assertEqual(self.candidate['words'][0]['start'], .12)

    def test_acoustic_gaps_wrong_words_and_low_confidence_stay_pending(self):
        for key, value in [('probability', .1), ('text','some'), ('start',.9)]:
            observed = copy.deepcopy(self.witness)
            observed[0][key] = value
            self.assertIsNone(reconcile(copy.deepcopy(self.candidate), observed, self.regions, 1))
        self.assertIsNone(reconcile(self.candidate, self.witness, [dict(start=.1,end=1.5)], 2))
        self.assertEqual(inspect(self.words, [], 1)[0], 'no_detected_speech')

    def test_alternate_aligner_requires_exact_complete_sequence(self):
        c = dict(words=[], segments=[dict(source_text='more time')])
        self.assertIsNone(reconcile(c, self.witness + [self.witness[-1]], self.regions, 1))
        self.assertIsNotNone(reconcile(c, self.witness, self.regions, 1))
        self.assertEqual(c['alignment_model'], 'Systran/faster-whisper-medium')
