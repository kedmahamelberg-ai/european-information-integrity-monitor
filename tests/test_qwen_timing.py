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
        self.assertFalse(reconcile(self.candidate, self.witness, [dict(start=.1,end=1.5)], 2)['complete'])
        self.assertEqual(inspect(self.words, [], 1)[0], 'no_detected_speech')

    def test_alternate_aligner_requires_exact_complete_sequence(self):
        c = dict(words=[], segments=[dict(source_text='more time')])
        self.assertIsNone(reconcile(c, self.witness + [self.witness[-1]], self.regions, 1))
        self.assertIsNotNone(reconcile(c, self.witness, self.regions, 1))
        self.assertEqual(c['alignment_model'], 'Systran/faster-whisper-medium')

    def test_acoustic_excerpt_changes_only_corroborated_collapsed_words(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest('NumPy required for local audio')
        from types import SimpleNamespace
        from timing_refinement import refine_points
        words = [dict(text=t,start=s,end=e) for t,s,e in
                 [('more',.2,.36),('of',.4,.4),('this',.48,.70)]]
        class Aligner:
            def align(self, audio, text, language):
                observed = [('more',.24,.40),('of',.40,.48),('this',.52,.74)]
                return [SimpleNamespace(items=[SimpleNamespace(text=t,start_time=s,end_time=e)
                                               for t,s,e in observed])]
        fixed = refine_points(Aligner(), np.zeros(16000), words, 'English')
        self.assertAlmostEqual(fixed[1]['start'],.36)
        self.assertAlmostEqual(fixed[1]['end'],.44)
        self.assertEqual(fixed[0],words[0])
        self.assertEqual(fixed[2],words[2])
        self.assertEqual(words[1]['end'],.4)

    def test_witness_reuses_vad_on_original_clock(self):
        from timing import speech_clips
        self.assertEqual(speech_clips([{'start':.1,'end':1.0},{'start':1.2,'end':1.75},
                                      {'start':3.5,'end':4.0}],4), [0,2.15,3.1,4])
