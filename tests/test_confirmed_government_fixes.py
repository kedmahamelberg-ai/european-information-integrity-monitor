"""Regressions for source-confirmed December failures; never call a model."""
import copy
import datetime as dt
import http.client
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as collector
import audit_government_sources as audit
from government_freshness import fresh_pending, preserve_model_holds, retain_native_publication_day
from government_topic_contract import topic_rationale_conflicts, TOPIC_REVIEW_VERSION
from continue_government_backlog import pending_work
from verify_government_source_coverage import verify_publication, PublicationNotReady
from government_reviews import apply_confirmed_corrections


class ConfirmedGovernmentFixes(unittest.TestCase):
    def test_independent_review_can_remove_false_positive_and_keep_secondary_topic(self):
        source = 'Vocational training must adapt to AI. A strategic water reserve will protect drinking water.'
        original = dict(topics=['artificial_intelligence', 'water'], relevance='related', roles=[],
                        topic_evidence={'artificial_intelligence': 'Vocational training must adapt to AI.',
                                        'water': 'A strategic water reserve will protect drinking water.'},
                        ticker_message='Government discusses AI and water.', evidence_status='reported')
        review = dict(topics=['water'], topic_checks={'water': original['topic_evidence']['water']},
                      short_rationale='The water reserve protects supply.', evidence_status='reported')
        confirmation = dict(confirmed_topics=['water'], short_rationale='The strategic water reserve protects drinking water.',
                            ticker_message='Government creates a strategic drinking-water reserve.')
        with patch.object(collector, 'ask_openai', side_effect=[review, confirmation]) as model:
            result = collector.review_topic_coverage(source, original)
        self.assertEqual(result['topics'], ['water'])
        self.assertEqual(result['relevance'], 'related')
        self.assertEqual(model.call_count, 2)
        self.assertIn('artificial_intelligence', model.call_args.kwargs['topic_candidates'])
        self.assertEqual(original['topics'], ['artificial_intelligence', 'water'])
        with patch.object(collector, 'ask_openai') as model:
            final, _ = collector.review_ai_connection(source, result, 'The government announced a water reserve.')
        model.assert_not_called()
        self.assertEqual(final['topics'], ['water'])

    def test_final_confirmation_cannot_deny_its_selected_topic(self):
        review = dict(topics=['artificial_intelligence'], topic_checks={'artificial_intelligence': 'AI safeguards'},
                      short_rationale='AI safeguards.', evidence_status='reported')
        bad = dict(confirmed_topics=['artificial_intelligence'],
                   short_rationale='Generic AI infrastructure and academies do not suffice for the AI topic.',
                   ticker_message='Government announces AI safeguards.')
        with patch.object(collector, 'ask_openai', side_effect=[review, bad]) as model:
            with self.assertRaisesRegex(collector.TopicCoverageError, 'rationale_contradicts_topic'):
                collector.review_topic_coverage('AI safeguards', dict(topics=[]))
        self.assertEqual(model.call_count, 2)

    def test_natural_topic_denials_and_legitimate_qualifications_are_distinct(self):
        self.assertTrue(topic_rationale_conflicts('Generic AI infrastructure does not suffice for the AI topic.', ['artificial_intelligence']))
        self.assertTrue(topic_rationale_conflicts('Cyber language does not establish the required security narrative.', ['cyber']))
        self.assertFalse(topic_rationale_conflicts('AI governance is supported, but military_defence is not selected.', ['artificial_intelligence']))
        self.assertFalse(topic_rationale_conflicts('The AI policy protects privacy without a newly quantified security risk.', ['artificial_intelligence']))
        self.assertFalse(topic_rationale_conflicts('No AI system is implemented yet; the proposed safeguards qualify.', ['artificial_intelligence']))

    def test_policy_change_invalidates_audit_cache_without_changing_records(self):
        item = dict(id='source', country_code='AD', url='https://www.govern.ad/source', title='Source')
        before = audit.audit_fingerprint(item)
        self.assertEqual(before, audit.audit_fingerprint(item))
        with patch.object(audit, 'TOPIC_GUIDANCE', audit.TOPIC_GUIDANCE + ' Revised evidence policy.'):
            self.assertNotEqual(before, audit.audit_fingerprint(item))
        with patch.object(audit, 'TOPIC_REVIEW_VERSION', 'changed-review'):
            self.assertNotEqual(before, audit.audit_fingerprint(item))

    def test_a_cleared_legacy_error_is_not_fresh_model_work(self):
        held = dict(classification_status='pending_classification', model_recovery_version='government-hybrid-7')
        self.assertFalse(fresh_pending(held))
        state = dict(calibration_complete=True, classification_progress=dict(run_id='1', classified=1), items=[held])
        self.assertEqual(pending_work(state, 1)[0], 0)
        preserve_model_holds([held])
        self.assertEqual(held['classification_status'], 'needs_review')
        self.assertEqual(held['classification_error'], 'legacy_recovery_requires_source_review')
        reviewed = dict(held, classification_status='provisional', source_reviewed=True)
        preserve_model_holds([reviewed])
        self.assertEqual(reviewed['classification_status'], 'provisional')

    def test_native_day_keeps_midnight_and_daylight_saving_correct(self):
        for country, stamp, expected in [('LU', '2026-12-01T23:00:00Z', '2026-12-02'),
                                         ('LU', '2026-06-30T22:00:00Z', '2026-07-01'),
                                         ('US', '2026-12-04T02:00:00Z', '2026-12-03')]:
            item = dict(country_code=country, published_at=stamp)
            retain_native_publication_day(item, collector.SOURCE_TIMEZONES)
            self.assertEqual(item['published_date'], expected)
            item['published_date'] = '2026-10-10'
            retain_native_publication_day(item, collector.SOURCE_TIMEZONES)
            self.assertEqual(item['published_date'], '2026-10-10')

    def test_native_day_backfill_preserves_signed_human_review(self):
        item = dict(country_code='LU', published_at='2026-12-01T23:00:00Z', human_reviewed=True)
        original = copy.deepcopy(item)
        retain_native_publication_day(item, collector.SOURCE_TIMEZONES)
        self.assertEqual(item, original)

    def test_denmark_search_sends_iso_dates_not_unparseable_slashes(self):
        source = next(x for x in collector.SOURCES if x['iso2'] == 'DK')
        with patch.object(collector.urllib.request, 'urlopen', return_value=io.BytesIO(b'{"totalCount":0,"items":[]}')) as request:
            collector.discover_denmark(source, dt.datetime(2026, 10, 1, tzinfo=dt.timezone.utc),
                                       dt.datetime(2026, 12, 4, tzinfo=dt.timezone.utc))
        payload = json.loads(request.call_args.args[0].data)
        self.assertEqual(payload['From'], '2026-10-01')
        self.assertEqual(payload['To'], '2026-12-04')

    def test_belarus_retries_a_dropped_read_once_and_preserves_denials(self):
        with patch.object(collector.urllib.request, 'urlopen', side_effect=[http.client.RemoteDisconnected(), io.BytesIO(b'{"index":[]}')]) as request, patch.object(collector.time, 'sleep'):
            self.assertEqual(collector.read_archive_search('same request'), {'index': []})
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[0], request.call_args_list[1])
        with patch.object(collector.urllib.request, 'urlopen', side_effect=HTTPError('url', 403, 'Forbidden', {}, None)) as request:
            with self.assertRaises(HTTPError): collector.read_archive_search('same request')
        self.assertEqual(request.call_count, 1)

    def test_exact_publication_check_only_waits_for_edge_propagation(self):
        report = dict(sources=[], active_country_codes=[], disabled_country_codes=[])
        expected = dict(as_of='new', items=[])
        read = Mock(side_effect=[dict(as_of='old', items=[]), expected])
        pause = Mock()
        result = verify_publication(report, expected, read, pause=pause)
        self.assertTrue(result['saved_publication_fields_match'])
        self.assertEqual(read.call_count, 2)
        pause.assert_called_once_with(5)
        wrong = dict(as_of='new', items=[dict(id='x', country_code='AD', url='https://www.govern.ad/x')])
        read = Mock(return_value=wrong)
        with self.assertRaisesRegex(ValueError, 'fields differ'):
            verify_publication(report, expected, read, pause=Mock())
        self.assertEqual(read.call_count, 1)

    def test_source_hash_change_cannot_apply_a_confirmed_old_correction(self):
        item = dict(id='review', source_text_sha256='changed', english_summary='New original.')
        correction = dict(id='review', review_origin='source_reviewed_agent', reviewed_source_sha256='old', english_summary='Old correction.')
        self.assertEqual(apply_confirmed_corrections([item], [correction]), ([], ['review']))
        self.assertEqual(item['english_summary'], 'New original.')

    def test_collection_publication_and_verification_keep_one_pages_lock(self):
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/government-news.yml').read_text()
        collect = workflow.split('  collect:\n', 1)[1]
        self.assertIn('group: pages', collect)
        self.assertIn('Deploy updated monitor', collect)
        self.assertIn('Verify official archive identities', collect)
        self.assertNotIn('\n  deploy:\n', collect)
        self.assertNotIn('\n  verify-coverage:\n', collect)


if __name__ == '__main__': unittest.main()
