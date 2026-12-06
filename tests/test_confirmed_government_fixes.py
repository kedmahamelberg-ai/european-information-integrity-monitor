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
    def test_six_source_bound_repairs_are_idempotent_and_preserve_signed_decisions(self):
        corrections = {row['id']:row for row in json.loads(
            (Path(__file__).resolve().parents[1]/'data/government_corrections.json').read_text())}
        fixtures = [{'classification_error': None,
          'classification_status': 'provisional',
          'id': '660a87019ebde50d9db4',
          'published_at': '2026-12-04T15:50:00+00:00',
          'relevance': 'related',
          'source_text_chars': 1981,
          'source_text_sha256': None,
          'title': 'Elisabeth Margue a participé au Conseil "Justice et affaires intérieures" à Bruxelles',
          'topics': ['terrorism_organised_crime', 'political_institutions', 'economic_financial_security'],
          'translated_text_chars': 1728,
          'url': 'https://gouvernement.lu/fr/actualites/toutes_actualites/communiques/2026/12-decembre/04-margue-conseil-justice.html'},
         {'classification_error': None,
          'classification_status': 'provisional',
          'id': '8e9d2086c38029b65b8e',
          'published_at': '2026-12-03T23:00:00+00:00',
          'relevance': 'related',
          'source_text_chars': 4976,
          'source_text_sha256': None,
          'title': 'U interesu Vlade Republike Hrvatske jačanje je stabilnosti i suradnje te rješavanje otvorenih '
                   'pitanja u susjedstvu',
          'topics': ['sovereignty_borders', 'diplomacy_alliances'],
          'translated_text_chars': 5624,
          'url': 'https://vlada.gov.hr/u-interesu-vlade-republike-hrvatske-jacanje-je-stabilnosti-i-suradnje-te-rjesavanje-otvorenih-pitanja-u-susjedstvu/47712'},
         {'classification_error': None,
          'classification_status': 'provisional',
          'id': '6a81574b21194cf3b3c2',
          'published_at': '2026-12-03T23:00:00+00:00',
          'relevance': 'related',
          'source_text_chars': 10313,
          'source_text_sha256': None,
          'title': 'Nastavljamo snažno podupirati gospodarski razvoj, energetsku sigurnost, prometnu povezanost i '
                   'europski put BiH',
          'topics': ['political_institutions', 'diplomacy_alliances'],
          'translated_text_chars': 11611,
          'url': 'https://vlada.gov.hr/nastavljamo-snazno-podupirati-gospodarski-razvoj-energetsku-sigurnost-prometnu-povezanost-i-europski-put-bih/47710'},
         {'classification_error': None,
          'classification_status': 'provisional',
          'id': '1c15621d5086e47a1d81',
          'published_at': '2026-12-03T05:00:00+00:00',
          'relevance': 'related',
          'source_text_chars': 6093,
          'source_text_sha256': '1ac7f6e6212879ca6a4af6d8078a45c54ff4f4a78b617d83bb810dec736d55b7',
          'title': 'Minister Valdez announces funding for the Women Entrepreneurship Knowledge Hub and launches the '
                   '2026 State of Women’s Entrepreneurship in Canada report',
          'topics': ['artificial_intelligence'],
          'translated_text_chars': 6093,
          'url': 'https://www.canada.ca/en/innovation-science-economic-development/news/2026/12/minister-valdez-announces-funding-for-the-women-entrepreneurship-knowledge-hub-and-launches-the-2026-state-of-womens-entrepreneurship-in-canada-report.html'},
         {'classification_error': 'invalid_focused_ai_evidence_or_copy',
          'classification_status': 'needs_review',
          'id': '26da0837661c36258ead',
          'published_at': '2026-12-02T05:00:00+00:00',
          'relevance': None,
          'source_text_chars': None,
          'source_text_sha256': '8177e244bb6ce15a89747915551708269854d0eca07db5563407196aff971cbc',
          'title': 'Update on the Global Affairs Canada Cyber Security Breach',
          'topics': None,
          'translated_text_chars': None,
          'url': 'https://www.canada.ca/en/global-affairs/news/2026/12/update-on-the-global-affairs-canada-cyber-security-breach.html'},
         {'classification_error': None,
          'classification_status': 'provisional',
          'id': '6a6ce3219f5e8c2a0d12',
          'published_at': '2026-12-01T16:00:00+00:00',
          'relevance': 'not_related',
          'source_text_chars': 818,
          'source_text_sha256': None,
          'title': 'China remains committed to integrating with world economy for shared development: premier',
          'topics': [],
          'translated_text_chars': 818,
          'url': 'https://english.www.gov.cn/news/202612/02/content_WS6b0fbcebc6d00ca5f9a0eb49.html'}]
        for original in fixtures:
            with self.subTest(id=original['id']):
                correction=corrections[original['id']]
                item=copy.deepcopy(original)
                if 'translation_evidence' in correction:
                    item['english_translation']=correction['translation_evidence']['english_translation']
                    item['translation_checkpoint']={'rejected':'retained input'}
                applied,stale=apply_confirmed_corrections([item],[correction])
                self.assertEqual((applied,stale),([item['id']],[]))
                self.assertEqual(item['published_at'],original['published_at'])
                self.assertFalse(item['human_reviewed'])
                before=copy.deepcopy(item)
                self.assertEqual(apply_confirmed_corrections([item],[correction]),([item['id']],[]))
                self.assertEqual(item,before)
                public=copy.deepcopy(original)
                self.assertEqual(apply_confirmed_corrections([public],[correction],public=True),([item['id']],[]))
                self.assertNotIn('english_translation',public)
                for change in ({'human_reviewed':True},{'source_text_sha256':'different full source'},
                               {'published_at':'2027-01-01T00:00:00Z'}):
                    changed={**original,**change};before=copy.deepcopy(changed)
                    self.assertEqual(apply_confirmed_corrections([changed],[correction]),([],[item['id']]))
                    self.assertEqual(changed,before)
                if item['id']=='1c15621d5086e47a1d81':
                    self.assertEqual(item['topics'],[]);self.assertEqual(item['relevance'],'not_related')
                if item['id']=='26da0837661c36258ead':
                    self.assertIn('artificial_intelligence',item['topics'])
                    self.assertNotIn('classification_error',item)
                    self.assertNotIn('translation_checkpoint',item)
                    self.assertIn('AI will make cyber attacks more pervasive',item['english_summary'])
                    self.assertIn('plans NATO',item['english_summary'])
                if item['id']=='6a6ce3219f5e8c2a0d12':
                    self.assertEqual(item['source_text_chars'],4876)
                    self.assertIn('economic_financial_security',item['topics'])
                    self.assertNotIn('artificial_intelligence',item['topics'])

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


class SourceIntegrityAndFinalDecision(unittest.TestCase):
    class Response:
        def __init__(self, body=b'complete source', status=200, headers=None):
            self.body, self.status, self.headers = body, status, headers or {}
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def geturl(self): return 'https://www.governo.it/official-source'
        def read(self, limit): return self.body[:limit]

    def test_partial_range_and_short_declared_response_are_discarded(self):
        partials = [self.Response(b'prefix', 206, {'Content-Range':'bytes 0-5/100'}),
                    self.Response(b'prefix', 200, {'Content-Length':'100'})]
        for partial in partials:
            with self.subTest(headers=partial.headers), \
                    patch.object(collector.urllib.request, 'urlopen', side_effect=[partial, self.Response()]) as get, \
                    patch.object(collector.time, 'sleep'):
                self.assertEqual(collector.fetch('https://www.governo.it/official-source')[1], b'complete source')
                self.assertEqual(get.call_count, 2)

    def test_full_range_is_accepted_only_when_all_bytes_are_present(self):
        response = self.Response(b'complete source', 206, {'Content-Range':'bytes 0-14/15'})
        with patch.object(collector.urllib.request, 'urlopen', return_value=response):
            self.assertEqual(collector._fetch_once('https://www.governo.it/official-source')[1], b'complete source')
        response.body = b'prefix'
        with patch.object(collector.urllib.request, 'urlopen', return_value=response):
            with self.assertRaises(http.client.IncompleteRead):
                collector._fetch_once('https://www.governo.it/official-source')

    def test_reader_bound_withholds_instead_of_returning_a_plausible_prefix(self):
        with patch.object(collector.urllib.request, 'urlopen', return_value=self.Response(b'a' * 101)):
            with self.assertRaisesRegex(RuntimeError, 'bounded reader limit'):
                collector._fetch_once('https://www.governo.it/official-source', limit=100)
        with patch.object(collector.urllib.request, 'urlopen', return_value=self.Response(b'a' * 100)):
            self.assertEqual(len(collector._fetch_once('https://www.governo.it/official-source', limit=100)[1]),100)

    def test_open_italian_body_cannot_be_classified_as_complete(self):
        markup = b'<div class="field-name-body"><p>' + b'A complete-looking prefix. ' * 8
        with self.assertRaisesRegex(RuntimeError, 'body is incomplete'):
            collector.italy_complete_article(markup, 'https://www.governo.it/it/articolo/example/1')
        full = markup + b'</p></div>'
        self.assertIn('complete-looking prefix', collector.italy_complete_article(full, 'https://www.governo.it/it/articolo/example/1')[0])

    def test_actor_code_is_not_limited_to_collected_publishers_or_similar_names(self):
        self.assertIn('IRN', collector.ROLE_ENTITY_CODES)
        self.assertNotIn('IR', collector.COLLECTOR_READY_CODES)
        for entity, correct in [('Iran','IRN'), ('Government of Iran','IRN'),
                                ('Ireland','IRL'), ('Canada','CAN')]:
            self.assertTrue(collector.role_country_codes_match({'roles':[{'entity':entity,'entity_code':correct}]}))
            self.assertFalse(collector.role_country_codes_match({'roles':[{'entity':entity,'entity_code':'GBR'}]}))
        self.assertFalse(collector.role_country_codes_match({'roles':[{'entity':'Iran','entity_code':'IRL'}]}))
        self.assertTrue(collector.role_country_codes_match({'roles':[{'entity':'G7 leaders','entity_code':'OTHER'}]}))
        self.assertIn('Iran is IRN',collector.topic_repair_feedback('role_country_code_mismatch'))

    def test_rejected_topic_does_not_borrow_its_positive_review_rationale(self):
        for topic in ['water', 'artificial_intelligence', 'maritime_security']:
            source = 'The complete supplied source.'
            original = dict(topics=[], relevance='not_related', roles=[],
                            short_rationale='No qualifying proposition.', ticker_message='A government announcement.')
            review = dict(topics=[topic], topic_checks={topic:source},
                          short_rationale=f'{topic} qualifies.', evidence_status='reported')
            final = dict(confirmed_topics=[], short_rationale='', ticker_message='')
            with self.subTest(topic=topic), patch.object(collector, 'ask_openai', side_effect=[review, final]):
                result = collector.review_topic_coverage(source, original)
            self.assertEqual(result['topics'], [])
            self.assertNotIn('qualifies', result['short_rationale'])
            final['short_rationale'] = 'The source discusses routine cooperation without a qualifying protective measure.'
            with patch.object(collector, 'ask_openai', side_effect=[review, final]):
                result = collector.review_topic_coverage(source, original)
            self.assertEqual(result['short_rationale'], final['short_rationale'])

    def test_classifier_schema_and_validation_agree_on_Iran_identity(self):
        from test_government_topic_contract import TopicContractTests
        fixture = TopicContractTests()
        answer = fixture.classification_answer()
        answer['evidence_status'] = 'reported'
        answer['roles'] = [dict(entity='Iran', entity_code='IRL', role='projecting_power',
                               evidence_quote='p1', rationale='Attacks threaten essential supplies.')]
        source = 'Iran’s attacks threaten water supply security, and policy addresses AI misuse.'
        with patch.dict(collector.os.environ, OPENAI_API_KEY='test'), fixture.call_classifier(answer) as request:
            with self.assertRaisesRegex(collector.TopicCoverageError, 'role_country_code_mismatch'):
                collector.ask_openai(source)
        self.assertEqual(request.call_count,1)
        answer['roles'][0]['entity_code']='IRN'
        with patch.dict(collector.os.environ, OPENAI_API_KEY='test'), fixture.call_classifier(answer) as request:
            result = collector.ask_openai(source)
        self.assertEqual(result['roles'][0]['entity_code'],'IRN')
        payload=json.loads(request.call_args.args[0].data)
        self.assertIn('IRN',payload['text']['format']['schema']['properties']['roles']['items']['properties']['entity_code']['enum'])
        self.assertIn('Iran uses IRN',payload['input'][0]['content'])

    def test_full_source_repair_is_idempotent_and_rejects_a_third_source(self):
        corrections = json.loads((Path(__file__).resolve().parents[1] / 'data/government_corrections.json').read_text())
        correction = next(c for c in corrections if c['id']=='2a5c14b42f7fad6500e6')
        row = dict(id=correction['id'],url=correction['source_url'],
                   title='G7 Leaders’ Statement on global energy security and market stability',
                   published_at='2026-10-02T14:41:46+00:00',source_text_chars=2002,
                   translated_text_chars=2002,source_text_sha256=correction['reviewed_source_sha256'],
                   english_translation='old prefix')
        self.assertEqual(apply_confirmed_corrections([row],[correction]),([row['id']],[]))
        self.assertEqual(row['source_text_chars'],2760)
        self.assertEqual(row['english_translation'],correction['translation_evidence']['english_translation'])
        self.assertEqual(row['roles'][1]['entity_code'],'IRN')
        self.assertIn('maritime_security',row['topics'])
        again=copy.deepcopy(row)
        self.assertEqual(apply_confirmed_corrections([row],[correction]),([row['id']],[]))
        self.assertEqual(row,again)
        row['source_text_sha256']='unreviewed third source'
        self.assertEqual(apply_confirmed_corrections([row],[correction]),([],[row['id']]))
        self.assertFalse(again['human_reviewed'])

    def test_old_Italian_cache_cannot_bypass_complete_response_checks(self):
        import hashlib
        prefix = 'A plausible but incomplete official source prefix. ' * 4
        complete = prefix + 'The complete original also protects maritime navigation.'
        row = dict(id='same',country_code='IT',url='https://www.governo.it/it/articolo/example/1',
                   text=prefix,source_extraction_version='italy-full-communique-v2',
                   source_text_sha256=hashlib.sha256(prefix.encode()).hexdigest())
        metadata=dict(text=complete,source_extraction_version=collector.ITALY_TEXT_POLICY,
                      source_text_sha256=hashlib.sha256(complete.encode()).hexdigest())
        with patch.object(collector,'italy_article_metadata',return_value=metadata.copy()) as read:
            self.assertEqual(collector.article_text(row),complete)
        read.assert_called_once()
        cached={**row,'text':complete}
        with patch.object(collector,'italy_article_metadata') as read:
            self.assertEqual(collector.article_text(cached),complete)
        read.assert_not_called()
        # A reader-policy transition alone must not trigger classification.
        prior=dict(id='same',country_code='IT',topics=['energy'],classification_status='provisional',
                   source_text_chars=len(complete),source_text_sha256=metadata['source_text_sha256'],
                   source_extraction_version='italy-full-communique-v2')
        before=copy.deepcopy(prior)
        self.assertFalse(collector.reconcile_italy_revision(prior,dict(country_code='IT',**metadata)))
        self.assertEqual(prior,before)


if __name__ == '__main__': unittest.main()
