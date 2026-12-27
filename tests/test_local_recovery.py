import importlib.util
from datetime import datetime, timezone, timedelta
from pathlib import Path
import os
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('local_recovery', Path(__file__).resolve().parents[1] / 'scripts/local_recovery.py')
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)

class LocalRecoveryTests(unittest.TestCase):
    def test_new_week_caption_only_sources_are_queued_until_whisper_verified(self):
        now = datetime(2026,12,27,tzinfo=timezone.utc)
        source = {'id':'abcdefghijk','batch':'2026-W52','caption_state':'saved'}
        self.assertEqual(recovery.candidates([source],[],now),[source])
        verified = {**source, 'transcript_policy':'verified_english_speech_v1'}
        self.assertEqual(recovery.candidates([verified],[],now),[])
        self.assertEqual(recovery.candidates([{**source,'batch':'2026-W51'}],[],now),[])

    def test_dns_failure_prevents_audio_attempt_and_cooldown(self):
        def unavailable(*_):
            raise OSError('sandbox DNS detail')
        with self.assertRaisesRegex(RuntimeError, 'direct Mac network access') as error:
            recovery.verify_audio_preflight(resolve=unavailable)
        self.assertNotIn('sandbox DNS detail', str(error.exception))

    def test_audio_preflight_rejects_unusable_private_cookie(self):
        previous = os.environ.get('EIIM_YOUTUBE_COOKIE_FILE')
        try:
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'cookies.txt'
                path.write_text('# Netscape HTTP Cookie File\n')
                os.environ['EIIM_YOUTUBE_COOKIE_FILE'] = str(path)
                with self.assertRaisesRegex(RuntimeError, 'invalid or expired'):
                    recovery.verify_audio_preflight(resolve=lambda *_: [('ready',)])
        finally:
            if previous is None:
                os.environ.pop('EIIM_YOUTUBE_COOKIE_FILE', None)
            else:
                os.environ['EIIM_YOUTUBE_COOKIE_FILE'] = previous

    def test_mac_stay_awake_is_bound_to_recovery_pid(self):
        calls = []
        marker = object()
        def spawn(command, **options):
            calls.append((command, options))
            return marker
        self.assertIs(
            recovery.keep_mac_awake(platform='darwin', pid=lambda: 4321, spawn=spawn),
            marker,
        )
        self.assertEqual(calls[0][0],
                         ['/usr/bin/caffeinate', '-dimsu', '-w', '4321'])
        self.assertTrue(calls[0][1]['start_new_session'])
        self.assertIsNone(recovery.keep_mac_awake(platform='linux', spawn=spawn))
        self.assertEqual(len(calls), 1)

    def test_private_cookie_path_is_configured_automatically(self):
        previous = os.environ.pop('EIIM_YOUTUBE_COOKIE_FILE', None)
        try:
            with tempfile.TemporaryDirectory() as folder:
                private = Path(folder)
                (private / 'cookies.txt').write_text('# Netscape HTTP Cookie File\n')
                recovery.configure_private_cookie(private)
                self.assertEqual(os.environ['EIIM_YOUTUBE_COOKIE_FILE'],
                                 str(private / 'cookies.txt'))
        finally:
            if previous is None:
                os.environ.pop('EIIM_YOUTUBE_COOKIE_FILE', None)
            else:
                os.environ['EIIM_YOUTUBE_COOKIE_FILE'] = previous

    def test_saved_expired_and_invalid_sources_never_enter_queue(self):
        now = datetime(2026,10,7,tzinfo=timezone.utc)
        source={'id':'abcdefghijk','batch':'2026-W40','caption_state':'unverified'}
        self.assertEqual(recovery.candidates([source],[],now),[source])
        for changes in ({'caption_state':'saved'},{'batch':'2026-W01'},{'id':'bad'}):
            self.assertEqual(recovery.candidates([{**source,**changes}],[],now),[])
        record={'record':{'batch_id':source['batch'],'video_id':source['id'],'payload':{
            'eligible': True, 'transcript_language': 'en',
            'transcript_complete': True, 'transcript_english':[{'text':'saved'}]}}}
        self.assertEqual(recovery.candidates([source],[record],now),[])

    def test_partial_audio_is_retryable_after_quality_cooldown(self):
        now = datetime(2026,10,21,tzinfo=timezone.utc)
        source={'id':'abcdefghijk','batch':'2026-W42','caption_state':'incomplete'}
        def partial(days):
            return {'record':{'batch_id':source['batch'],'video_id':source['id'],'payload':{
                'eligible': True, 'transcript_language': 'en',
                'transcript_complete': False, 'transcript_english':[{'text':'fragment'}],
                'audio_attempted_at':(now-timedelta(days=days)).isoformat()}}}
        self.assertEqual(recovery.candidates([source],[partial(2)],now),[])
        self.assertEqual(recovery.candidates([source],[partial(8)],now),[source])

    def test_cooldowns_and_untouched_first(self):
        now = datetime(2026,10,7,tzinfo=timezone.utc)
        old={'id':'abcdefghijk','batch':'2026-W40'}; fresh={**old,'id':'12345678901'}
        def row(days,reason):
            return {'record':{'batch_id':old['batch'],'video_id':old['id'],'payload':{
                'audio_attempted_at':(now-timedelta(days=days)).isoformat(),'failure_reason':reason}}}
        self.assertEqual(recovery.candidates([old,fresh],[row(.5,'AudioAccessUnavailable')],now),[fresh])
        self.assertEqual(recovery.candidates([old,fresh],[row(2,'AudioAccessUnavailable')],now),[fresh,old])
        self.assertEqual(recovery.candidates([old],[row(2,'AudioNoUsableSpeech')],now),[])

    def test_newest_week_precedes_older_untouched_sources(self):
        now = datetime(2026, 12, 14, tzinfo=timezone.utc)
        older = {'id': 'abcdefghijk', 'batch': '2026-W49'}
        current = {'id': '12345678901', 'batch': '2026-W50'}
        due_retry = {'record': {
            'batch_id': current['batch'], 'video_id': current['id'],
            'payload': {
                'audio_attempted_at': (now - timedelta(days=2)).isoformat(),
                'failure_reason': 'AudioAccessUnavailable',
            },
        }}
        self.assertEqual(recovery.candidates([older, current], [due_retry], now),
                         [current, older])

class ContinuationTests(unittest.TestCase):
    def run_queue(self, size, *, seconds_per_video=1, budget=14400, blocked=False):
        clock = [0]
        readers, written, states = [], [], []
        class Reader:
            def __init__(self, max_videos, max_seconds):
                self.limit, self.seconds = max_videos, max_seconds
                self.started = clock[0]
                self.attempted = 0
                self.stopped = None
                readers.append(self)
            def check(self, source):
                if self.attempted >= self.limit or clock[0]-self.started >= self.seconds:
                    self.stopped = 'audio_run_limit'
                    return None
                self.attempted += 1
                clock[0] += seconds_per_video
                if blocked:
                    self.stopped = 'audio_access_unavailable'
                    return {'failure_reason':'AudioAccessBlocked'}
                return {'transcript_english':[{'text':'private evidence'}]}
        result = recovery.recover_queue(
            [{'id':str(i), 'batch':'2026-W40'} for i in range(size)],
            lambda source, result: written.append(source['id']), states.append,
            reader_factory=Reader, clock=lambda:clock[0], max_seconds=budget)
        return result, readers, written, states

    def test_source_duration_reaches_audio_worker(self):
        seen = []
        class Reader:
            def __init__(self, max_videos, max_seconds):
                self.stopped = None
            def check(self, source):
                seen.append(source)
                return {"eligible": False, "failure_reason": "AudioTimedOut"}
        source = {"id": "abcdefghijk", "batch": "2026-W50",
                  "engagement": {"duration": "PT1H17M27S"}}
        recovery.recover_queue([source], lambda *_: None, lambda *_: None,
                               reader_factory=Reader)
        self.assertEqual(seen[0]["engagement"]["duration"], "PT1H17M27S")

    def test_157_sources_continue_across_80_source_boundary_without_duplicates(self):
        final, readers, written, states = self.run_queue(157)
        self.assertEqual([r.attempted for r in readers], [80,77])
        self.assertEqual(len(set(written)),157)
        self.assertEqual(final['stop_reason'],'eligible_queue_complete')
        self.assertEqual(final['remaining_eligible'],0)
        self.assertNotIn('private evidence',str(states))

    def test_45_minute_chunk_continues_automatically(self):
        final, readers, written, _ = self.run_queue(100, seconds_per_video=60)
        self.assertEqual([r.attempted for r in readers],[45,45,10])
        self.assertEqual(len(written),100)
        self.assertEqual(final['status'],'complete')

    def test_session_limit_preserves_remaining_work_for_next_checkpoint(self):
        final, readers, written, _ = self.run_queue(100, seconds_per_video=60,budget=300)
        self.assertEqual(len(written),5)
        self.assertEqual(final['remaining_eligible'],95)
        self.assertEqual(final['stop_reason'],'session_time_limit')

    def test_access_block_is_not_retried_as_normal_chunk_boundary(self):
        final, readers, written, _ = self.run_queue(100, blocked=True)
        self.assertEqual(len(readers),1)
        self.assertEqual(len(written),1)
        self.assertEqual(final['remaining_eligible'],99)
        self.assertEqual(final['stop_reason'],'audio_access_unavailable')
