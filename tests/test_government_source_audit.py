"""Verify source-audit cursor, date checks and change detection."""
import datetime as dt
import copy
import io
import json
import urllib.error
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_government_sources as audit
from audit_government_sources import (audit_fingerprint, audit_one,
                                      reconcile_findings, select_batch,
                                      supported_issue)


class SnapshotReadTests(unittest.TestCase):
    @patch("audit_government_sources.time.sleep")
    @patch("audit_government_sources.urllib.request.urlopen")
    def test_timeout_once_then_valid_snapshot(self, fetch, sleep):
        for error in (TimeoutError(), urllib.error.URLError(TimeoutError())):
            fetch.reset_mock()
            sleep.reset_mock()
            fetch.side_effect = [error, io.BytesIO(b'{"items":[{"id":"one"}]}')]
            self.assertEqual(audit.fetch_snapshot()["items"], [{"id": "one"}])
            self.assertEqual(fetch.call_count, 2)
            sleep.assert_called_once_with(3)

    @patch("audit_government_sources.time.sleep")
    @patch("audit_government_sources.urllib.request.urlopen")
    def test_response_body_timeout_is_bounded(self, fetch, sleep):
        fetch.return_value.__enter__.return_value.read.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            audit.fetch_snapshot()
        self.assertEqual(fetch.call_count, 2)
        sleep.assert_called_once_with(3)

    @patch("audit_government_sources.urllib.request.urlopen")
    def test_denial_and_invalid_snapshots_are_never_retried(self, fetch):
        for result, error in [
            (urllib.error.HTTPError(audit.PUBLIC, 403, "Denied", {}, None), urllib.error.HTTPError),
            (io.BytesIO(b'{}'), RuntimeError),
            (io.BytesIO(b'{"items":[{"id":"a"},{"id":"a"}]}'), RuntimeError),
            (io.BytesIO(b'{'), ValueError),
        ]:
            fetch.reset_mock()
            fetch.side_effect = [result]
            with self.assertRaises(error):
                audit.fetch_snapshot()
            self.assertEqual(fetch.call_count, 1)


class SourceAuditTests(unittest.TestCase):
    def setUp(self):
        self.item = {"id": "example-id", "country_code": "CA",
                     "url": "https://www.canada.ca/en/example.html",
                     "title": "Official release",
                     "published_at": "2026-10-29T04:00:00+00:00",
                     "published_date": "2026-10-29",
                     "english_summary": "Funding announced.",
                     "ticker_message": "Funding announced.",
                     "relevance": "not_related", "topics": [],
                     "source_text_chars": 100}

    def test_final_answer_ignores_commentary_and_joins_only_its_chunks(self):
        result = {"status": "completed", "output": [
            {"type": "message", "role": "assistant", "phase": "commentary",
             "content": [{"type": "output_text", "text": "I will compare the source."}]},
            {"type": "message", "role": "assistant", "phase": "final_answer",
             "content": [{"type": "output_text", "text": '{"issues":'},
                         {"type": "output_text", "text": '[]}'}]}]}
        self.assertEqual(audit.parse_audit_response(result), [])

    def test_ambiguous_malformed_or_partial_model_answers_fail_closed(self):
        def message(text):
            return {"type": "message", "content": [{"type": "output_text", "text": text}]}
        issue = {"field": "topics", "kind": "label", "evidence": "A quote",
                 "explanation": "A concrete mismatch"}
        for result in [
            {"status": "incomplete", "output_text": '{"issues":[]}'},
            {"status": "completed", "output": [message('1. {"issues":[]}')]},
            {"status": "completed", "output": [message('{"issues":[]}'),
                 message(json.dumps({"issues": [issue]}))]},
            {"status": "completed", "output_text": '{"issues":"none"}'},
            {"status": "completed", "output": [dict(message('{"issues":[]}'), status="incomplete")]},
            {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "refusal", "refusal": "Cannot compare"}]}]},
        ]:
            with self.subTest(result=result), self.assertRaises(audit.AuditEvaluationError):
                audit.parse_audit_response(result)

    def test_failed_response_retains_shape_without_saving_source_or_generated_text(self):
        with self.assertRaises(audit.AuditEvaluationError) as failure:
            audit.parse_audit_response({"status": "completed", "id": "resp-test", "output": [
                {"phase": "final_answer", "content": [{"type": "output_text", "text": "broken"}]}]})
        diagnostics = failure.exception.diagnostics
        self.assertEqual(diagnostics["response_id"], "resp-test")
        self.assertEqual(diagnostics["messages"][0]["text_chars"], 6)
        self.assertNotIn("broken", json.dumps(diagnostics))

    def test_unchanged_failed_model_input_is_not_retried_after_a_day(self):
        now = dt.datetime.now(dt.timezone.utc)
        old = (now - dt.timedelta(days=3)).isoformat()
        attempted = {self.item["id"]: {"fingerprint": audit_fingerprint(self.item),
                                      "record_fingerprint": audit.record_fingerprint(self.item),
                                      "at": old, "outcome": "evaluation_incomplete"}}
        self.assertEqual(select_batch([self.item], {}, attempted, 15, now), [])
        attempted[self.item["id"]].pop("outcome")
        findings = {self.item["id"]: {"status": "evaluation_incomplete"}}
        self.assertEqual(select_batch([self.item], {}, attempted, 15, now, findings=findings), [])
        # Publisher-access failures can be checked again without repeating a failed model call.
        self.assertEqual(select_batch([self.item], {}, attempted, 15, now), [self.item])
        changed = dict(self.item, english_summary="Source-reviewed corrected summary.")
        self.assertEqual(select_batch([changed], {}, attempted, 15, now, findings=findings), [changed])

    def test_prompt_change_alone_never_releases_an_unchanged_model_failure(self):
        now=dt.datetime.now(dt.timezone.utc)
        attempted={self.item['id']:{'fingerprint':'prior-policy','at':now.isoformat(),
                    'outcome':'evaluation_incomplete'}}
        self.assertEqual(select_batch([self.item],{},attempted,15,now),[])
        attempted[self.item['id']]['record_fingerprint']=audit.record_fingerprint(self.item)
        self.assertEqual(select_batch([self.item],{},attempted,15,now),[])

    def test_progress_does_not_count_stale_checks_or_open_findings_as_clean(self):
        second = dict(self.item, id="second")
        checked = {self.item["id"]: {"fingerprint": audit_fingerprint(self.item)},
                   second["id"]: {"fingerprint": "old"}, "removed": {}}
        progress = audit.audit_progress([self.item, second], checked,
                                       {self.item["id"]: {"status": "candidate_requires_source_review"}})
        self.assertEqual(progress["current_fingerprint_checked"], 1)
        self.assertEqual(progress["current_without_findings"], 0)
        self.assertEqual(progress["awaiting_current_comparison"], 1)

    def test_reported_holds_require_current_inputs_and_include_interrupted_attempts(self):
        attempted = {self.item['id']: {'fingerprint': audit_fingerprint(self.item),
            'record_fingerprint': audit.record_fingerprint(self.item), 'outcome': 'started'}}
        progress = audit.audit_progress([self.item], {}, {}, attempted)
        self.assertEqual(progress['held_model_ids'], [self.item['id']])
        changed = dict(self.item, english_summary='Corrected from the original source.')
        progress = audit.audit_progress([changed], {},
            {self.item['id']: {'status': 'evaluation_incomplete'}}, attempted)
        self.assertEqual(progress['held_model_evaluations'], 0)
        self.assertEqual(progress['stored_open_findings_on_present_records'], 1)

    def test_literal_english_quote_and_model_decode_failure_are_distinct(self):
        item = dict(self.item, country_code="US", viewpoints=[{"evidence_quote": "Funds one province"}])
        source = "The program funds all regions through federal development agencies."
        with patch.object(audit, "article_text", return_value=source), patch.object(
                audit, "audit_model", return_value=[]):
            issue, = audit_one(item)
            self.assertIn("viewpoints[0]", issue["explanation"])
        with patch.object(audit, "article_text", return_value=source), patch.object(
                audit, "audit_model", side_effect=json.JSONDecodeError("Extra data", "{}", 1)):
            with self.assertRaises(audit.AuditEvaluationError) as failure:
                audit_one(item)
            self.assertEqual(failure.exception.confirmed_issues, [issue])

    def test_available_article_with_a_missing_classification_cannot_pass_as_clean(self):
        held = dict(self.item, country_code="US", classification_status="needs_review",
                    classification_error="summary_exceeds_45_words", relevance=None)
        with patch.object(audit, "article_text", return_value="Full official article. " * 5), patch.object(
                audit, "audit_model", return_value=[]):
            issue, = audit_one(held)
        self.assertEqual(issue["field"], "classification_status")
        self.assertTrue(audit.supported_issue(held, issue))
        released = dict(held, classification_status="provisional", relevance="related")
        self.assertFalse(audit.supported_issue(released, issue))
        self.assertNotEqual(audit_fingerprint(held), audit_fingerprint(released))

    def test_complete_long_resolution_reaches_the_auditor(self):
        item = dict(self.item, country_code="CN", source_text_chars=97802)
        source = "x" * 97802
        with patch.object(audit, "article_text", return_value=source), patch.object(
                audit, "official_page_metadata", return_value=(None, None)), patch.object(
                audit, "audit_model", return_value=[]) as model:
            self.assertEqual(audit_one(item), [])
            self.assertEqual(model.call_args.args[0], source)
        with patch.object(audit, "article_text", return_value="x" * 120001), patch.object(
                audit, "audit_model") as model:
            with self.assertRaisesRegex(RuntimeError, "exceeds audit model limit"):
                audit_one(item)
            model.assert_not_called()

    def test_new_published_label_reopens_checked_item(self):
        now = dt.datetime.now(dt.timezone.utc)
        original = audit_fingerprint(self.item)
        self.assertEqual(select_batch([self.item], {
            "example-id": {"fingerprint": original}}, {}, 15, now), [])
        self.item["topics"] = ["artificial_intelligence"]
        self.assertEqual([x["id"] for x in select_batch([self.item], {
            "example-id": {"fingerprint": original}}, {}, 15, now)],
            ["example-id"])

    def test_changed_speaker_or_rationale_reopens_the_source_audit(self):
        original = audit_fingerprint(self.item)
        self.item["viewpoints"] = [{"speaker": "An incorrect person"}]
        self.assertNotEqual(audit_fingerprint(self.item), original)
        issue = {"field": "viewpoints", "kind": "translation",
                 "evidence": "The official article names another person.",
                 "explanation": "The published speaker is mistranslated."}
        self.assertTrue(supported_issue(self.item, issue))
        before = audit_fingerprint(self.item)
        self.item["short_rationale"] = "The rationale contradicts the topic list."
        self.assertNotEqual(audit_fingerprint(self.item), before)

    def test_deferred_failure_does_not_block_other_ids(self):
        now = dt.datetime.now(dt.timezone.utc)
        item2 = dict(self.item, id="example-next", country_code="CN")
        previous = {"example-id": {"fingerprint": audit_fingerprint(self.item),
                    "at": now.isoformat()}}
        self.assertEqual([x["id"] for x in
            select_batch([self.item, item2], {}, previous, 15, now)],
            ["example-next"])

    def test_due_source_access_retry_follows_never_attempted_item(self):
        now = dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc)
        old = dict(self.item, id='a-source-403', published_date='2026-10-10',
                   published_at='2026-10-10T09:00:00+00:00')
        new = dict(old, id='z-never-attempted')
        attempted = {old['id']: {'fingerprint': audit_fingerprint(old),
                     'at': (now-dt.timedelta(hours=25)).isoformat(),
                     'outcome': 'source_unverified'}}
        batch = select_batch([old, new], {}, attempted, 2, now,
                             seen_ids={old['id'],new['id']})
        self.assertEqual([item['id'] for item in batch],
                         ['z-never-attempted','a-source-403'])
        self.assertEqual([item['id'] for item in select_batch(
                         [old], {}, attempted, 1, now, seen_ids={old['id']})],
                         ['a-source-403'])

    def test_new_or_changed_publication_precedes_backlog(self):
        now = dt.datetime(2026, 11, 18, tzinfo=dt.timezone.utc)
        old = dict(self.item, id="a-old", published_date="2026-10-01", published_at="2026-10-01T04:00:00+00:00")
        changed = dict(old, id="z-changed", topics=["artificial_intelligence"],
                       published_date="2026-11-18", published_at="2026-11-18T04:00:00+00:00")
        new = dict(self.item, id="z-new", country_code="HR", published_date="2026-11-18",
                   published_at="2026-11-18T08:00:00+00:00")
        checked = {"z-changed": {"fingerprint": audit_fingerprint(old)}}
        batch = select_batch([old, new, changed], checked, {}, 3, now,
                             seen_ids={"a-old", "z-changed"})
        self.assertEqual([item["id"] for item in batch],
                         ["z-new", "z-changed", "a-old"])

    def test_verified_short_agenda_is_not_an_attachment_stub(self):
        item = dict(self.item, country_code='PT', source_text_chars=65)
        with patch('audit_government_sources.article_text',
                   return_value='Brussels, 10:00: Prime minister attends the European Council.'), \
             patch('audit_government_sources.audit_model', return_value=[]):
            self.assertEqual(audit_one(item), [])

    def test_recent_never_audited_record_precedes_ruleset_rechecks(self):
        now = dt.datetime(2026,11,26,tzinfo=dt.timezone.utc)
        old = dict(self.item, id='old', published_at='2026-11-25T04:00:00+00:00')
        fresh = dict(old,id='fresh')
        batch = select_batch([old,fresh],{'old':{'fingerprint':'old-ruleset'}},{},1,now,
                             seen_ids={'old','fresh'})
        self.assertEqual([x['id'] for x in batch],['fresh'])

    def test_matching_local_time_is_not_a_date_finding(self):
        issue = dict(field='published_at',kind='date',evidence='12:20 local time',
                     explanation='The UTC value corresponds to 12:20, matching the article’s local date and time.')
        self.assertFalse(supported_issue(self.item,issue))

    def test_old_coverage_rechecks_do_not_starve_recent_publication(self):
        now = dt.datetime(2026,11,26,tzinfo=dt.timezone.utc)
        old = dict(self.item, id='old', published_at='2026-10-01T04:00:00+00:00')
        fresh = dict(self.item, id='fresh', published_at='2026-11-25T04:00:00+00:00')
        batch = select_batch([old,fresh], {'old':{'fingerprint':'old-ruleset'}}, {}, 1, now,
                             seen_ids={'old','fresh'})
        self.assertEqual([x['id'] for x in batch], ['fresh'])

    def test_pending_record_enters_audit_after_classification(self):
        now = dt.datetime(2026, 11, 18, tzinfo=dt.timezone.utc)
        item = dict(self.item, classification_status="pending_classification")
        self.assertEqual(select_batch([item], {}, {}, 15, now), [])
        item["classification_status"] = "provisional"
        self.assertEqual([x["id"] for x in select_batch([item], {}, {}, 15, now)],
                         ["example-id"])

    def test_canada_source_date_conflict_is_recorded(self):
        with patch("audit_government_sources.article_text",
                   return_value="A full official article. " * 10), \
             patch("audit_government_sources.canada_release_date",
                   return_value=dt.date(2026, 10, 27)), \
             patch("audit_government_sources.audit_model", return_value=[]):
            issues = audit_one(self.item)
        self.assertTrue(any(issue["field"] == "published_at" for issue in issues))

    def test_china_archive_local_day_is_not_utc_date_fault(self):
        item = dict(self.item, country_code="CN",
                    url="https://english.www.gov.cn/news/202611/19/content_WSabc.html",
                    published_at="2026-11-18T16:00:00+00:00",
                    published_date="2026-11-19")
        issue = {"field": "published_at", "kind": "date",
                 "evidence": "SHENZHEN, Nov. 19",
                 "explanation": "Saved UTC timestamp is one day earlier."}
        self.assertFalse(supported_issue(item, issue))
        item["published_date"] = "2026-11-18"
        self.assertTrue(supported_issue(item, issue))

    def test_china_portal_heading_overrules_internal_speech_title(self):
        item = dict(self.item, country_code="CN",
                    url="https://english.www.gov.cn/news/202611/19/content_WSabc.html",
                    title="Full text: Remarks at the APEC meeting")
        markup = (b'<meta name="publishdate" content="2026-11-19" />'
                  b'<div class="Artical_Title ">Full text: Remarks at the APEC meeting</div>')
        with patch("audit_government_sources.fetch", return_value=(None, markup)):
            title, day = audit.china_page_metadata(item)
        self.assertEqual(day, "2026-11-19")
        issue = {"field": "title", "kind": "source_extraction",
                 "evidence": "Body speech has a different title.",
                 "explanation": "The saved title omits the internal speech title."}
        self.assertFalse(supported_issue(item, issue, official_title=title))

    def test_no_op_is_removed_but_material_editorial_issue_remains(self):
        no_op = {"field": "title", "kind": "source_extraction",
                 "evidence": "Official heading", "explanation": "The saved title matches the official article."}
        issue = {"field": "ticker_message", "kind": "editorial",
                 "evidence": "The official page describes a draft regulation.",
                 "explanation": "The ticker says the requirements are already set."}
        findings = {"example-id": {"status": "candidate_requires_source_review",
                                   "issues": [no_op, issue]}}
        reconcile_findings(findings, [self.item])
        self.assertEqual(findings["example-id"]["issues"], [issue])

    def test_unsupported_ai_label_is_not_removed_as_no_op(self):
        issue = {"field": "topics", "kind": "label",
                 "evidence": "AI appears only in a list of economic sectors.",
                 "explanation": "The saved AI label is unsupported; this is not a substantive AI action."}
        self.assertTrue(supported_issue(self.item, issue))

    def test_explicit_terminal_no_factual_mismatch_is_not_a_finding(self):
        case=json.loads((Path(__file__).parent/'fixtures/dec2-canada-explicit-audit-nonfinding.json').read_text())
        self.assertFalse(supported_issue(case['item'],case['finding']['issues'][0]))
        self.assertEqual(audit_fingerprint(case['item']),case['expected_audit_fingerprint'])
        self.assertEqual(audit.AUDIT_RULESET_VERSION,4)

    def test_qualified_or_quoted_factual_mismatch_text_keeps_real_claims(self):
        issue={'field':'english_summary','kind':'source_extraction','evidence':'The source describes a proposed measure.'}
        for explanation in [
            'There is no factual mismatch in the title, but the summary changes the proposal to a completed action.',
            'The document says "no factual mismatch", but the summary gives a different date.',
            'The summary has a factual mismatch: the proposal is not yet implemented.']:
            self.assertTrue(supported_issue(self.item,{**issue,'explanation':explanation}))

    def test_existing_cache_prunes_only_the_terminal_nonfinding_without_model_replay(self):
        case=json.loads((Path(__file__).parent/'fixtures/dec2-canada-explicit-audit-nonfinding.json').read_text())
        item=case['item'];ident=item['id'];fingerprint=audit_fingerprint(item)
        state={'version':1,'checked':{ident:{'fingerprint':fingerprint,'issue_count':1}},
               'attempted':{ident:{'fingerprint':fingerprint,'outcome':'completed'}},
               'findings':{ident:copy.deepcopy(case['finding'])},
               'backfill_cohorts':{'pinned':{'ids':[ident],'policy_sha256':'preserve-policy'}},
               'seen_ids':[ident]}
        before=copy.deepcopy(state)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'audit.json';report=Path(directory)/'report.json'
            path.write_text(json.dumps(state))
            with patch.object(audit,'STATE',path),patch.object(audit,'REPORT',report), \
                 patch.object(audit,'fetch_snapshot',return_value={'as_of':'2026-12-08','items':[item]}), \
                 patch.object(audit,'audit_one') as model,patch.object(audit,'article_text') as source, \
                 patch.object(sys,'argv',['audit','--limit','1']):
                audit.main()
            saved=json.loads(path.read_text());output=json.loads(report.read_text())
            self.assertNotIn(ident,saved['findings'])
            for key in ['checked','attempted','backfill_cohorts']:
                self.assertEqual(saved[key],before[key])
            self.assertEqual(output['newly_attempted_ids'],[])
            model.assert_not_called();source.assert_not_called()
        # A mixed result retains its concrete fault; held input states are never pruned.
        real={'field':'ticker_message','kind':'editorial','evidence':'The measure is proposed.',
              'explanation':'The ticker incorrectly claims the measure is already implemented.'}
        mixed={ident:{'status':'candidate_requires_source_review',
                      'issues':case['finding']['issues']+[real]}}
        reconcile_findings(mixed,[item]);self.assertEqual(mixed[ident]['issues'],[real])
        for status in ['evaluation_incomplete','source_unverified']:
            held={ident:{'status':status,'issues':copy.deepcopy(case['finding']['issues'])}}
            expected=copy.deepcopy(held);reconcile_findings(held,[item]);self.assertEqual(held,expected)

    def test_source_reviewed_canada_false_allegations_are_removed_exactly(self):
        case = json.loads((Path(__file__).parent / 'fixtures' /
            'dec9-canada-source-audit-nonfinding.json').read_text())
        item = case['item']
        ident = item['id']
        self.assertEqual(audit.record_fingerprint(item),
                         case['expected_record_fingerprint'])
        self.assertEqual(audit.SOURCE_REVIEWED_NONFINDINGS[ident]['record_fingerprint'],
                         case['expected_record_fingerprint'])
        findings = {ident: copy.deepcopy(case['finding'])}
        reconcile_findings(findings, [item])
        self.assertNotIn(ident, findings)

        # A new claim or changed saved record needs its own source review.
        new_issue = dict(case['finding']['issues'][0],
                         explanation='The saved date differs from a newly revised page.')
        findings = {ident: {'status': 'candidate_requires_source_review',
                            'issues': case['finding']['issues'] + [new_issue]}}
        reconcile_findings(findings, [item])
        self.assertEqual(findings[ident]['issues'], [new_issue])
        changed_item = dict(item, published_date='2026-10-28')
        findings = {ident: copy.deepcopy(case['finding'])}
        reconcile_findings(findings, [changed_item])
        self.assertEqual(findings[ident]['issues'], case['finding']['issues'])

        # Provider holds are never silently dismissed, even with exact issue text.
        held = {ident: dict(case['finding'], status='evaluation_incomplete')}
        reconcile_findings(held, [item])
        self.assertEqual(held[ident]['issues'], case['finding']['issues'])

    def test_plan_identifies_malta_without_running_model_or_saving_state(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            output = Path(directory) / "output.txt"
            malta = dict(self.item, country_code="MT")
            with patch.object(audit, "STATE", state), \
                 patch.object(audit, "fetch_snapshot", return_value={
                     "as_of": "2026-11-19T08:00:00+00:00", "items": [malta]}), \
                 patch.object(audit, "audit_one") as review, \
                 patch.object(sys, "argv", ["audit_government_sources.py", "--plan"]), \
                 patch.dict("os.environ", {"GITHUB_OUTPUT": str(output)}):
                audit.main()
            review.assert_not_called()
            self.assertFalse(state.exists())
            self.assertEqual(output.read_text(), "needs_malta=true\n")

    def test_longer_current_source_alone_is_not_an_extraction_fault(self):
        with patch("audit_government_sources.article_text",
                   return_value="A full official article. " * 8), \
             patch("audit_government_sources.canada_release_date",
                   return_value=dt.date(2026, 10, 29)), \
             patch("audit_government_sources.audit_model", return_value=[]):
            self.assertEqual(audit_one(self.item), [])

    def test_saved_cursor_skips_unchanged_item_on_next_run(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "state.json"
            report = Path(directory) / "report.json"
            with patch.object(audit, "STATE", state), \
                 patch.object(audit, "REPORT", report), \
                 patch.object(audit, "fetch_snapshot", return_value={
                     "as_of": "2026-11-18T20:00:00+00:00", "items": [self.item]}), \
                 patch.object(audit, "audit_one", return_value=[]) as review, \
                 patch.object(sys, "argv", ["audit_government_sources.py", "--limit", "1"]):
                audit.main()
                audit.main()
            self.assertEqual(review.call_count, 1)
            self.assertEqual(json.loads(state.read_text())["checked"]["example-id"]
                             ["fingerprint"], audit_fingerprint(self.item))
            self.assertEqual(json.loads(state.read_text())["seen_ids"], ["example-id"])

    def test_source_reader_cannot_replace_saved_fields_or_nested_quotes(self):
        item = dict(self.item, country_code='IT', roles=[{'evidence_quote':'Saved quote'}])
        original = copy.deepcopy(item)
        def reader(working):
            working.update(published_at='2026-10-30T12:00:00+00:00',
                           published_date='2026-10-30', source_text_sha256='retrieved-hash')
            working['roles'][0]['evidence_quote'] = 'Reader-side change'
            return 'Complete official communiqué. ' * 4
        with patch.object(audit, 'article_text', side_effect=reader), \
             patch.object(audit, 'audit_model', return_value=[]) as model:
            audit_one(item)
        self.assertEqual(item, original)
        self.assertEqual(model.call_args.args[1], original)
        self.assertEqual(model.call_args.kwargs['official_date'], '2026-10-30')
        self.assertEqual(model.call_args.kwargs['source_metadata']['published_at'],
                         '2026-10-30T12:00:00+00:00')
        self.assertEqual(audit_fingerprint(item), audit_fingerprint(original))

    def test_exact_completed_mutation_repair_is_compared_once_then_stays_current(self):
        item = dict(self.item, country_code='IT')
        original = copy.deepcopy(item)
        fingerprint = audit_fingerprint(item)
        repair = {'published_fingerprint':fingerprint, 'mutated_fingerprint':'bad-reader-input'}
        recent = dt.datetime.now(dt.timezone.utc).isoformat()
        finding = {'field':'published_date', 'kind':'date', 'evidence':'30 October',
                   'explanation':'The source publication date differs from the saved date.'}
        def reader(working):
            working.update(published_at='2026-10-30T12:00:00+00:00', published_date='2026-10-30')
            return 'Complete official communiqué. ' * 4
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)/'state.json'; report = Path(directory)/'report.json'
            state.write_text(json.dumps({'version':1,
                'checked':{item['id']:{'fingerprint':'bad-reader-input'}}, 'findings':{},
                'attempted':{item['id']:{'fingerprint':fingerprint,'at':recent,'outcome':'completed'}}}))
            with patch.object(audit,'STATE',state), patch.object(audit,'REPORT',report), \
                 patch.object(audit,'SOURCE_INPUT_REPAIRS',{item['id']:repair}), \
                 patch.object(audit,'fetch_snapshot',return_value={'items':[item]}), \
                 patch.object(audit,'article_text',side_effect=reader), \
                 patch.object(audit,'audit_model',return_value=[finding]) as model, \
                 patch.object(sys,'argv',['audit','--limit','1']):
                audit.main(); audit.main()
            saved = json.loads(state.read_text())
            self.assertEqual(model.call_count,1)
            self.assertEqual(item,original)
            self.assertEqual(saved['checked'][item['id']]['fingerprint'],fingerprint)
            self.assertEqual(saved['findings'][item['id']]['issues'],[finding])
            self.assertEqual(json.loads(report.read_text())['current_fingerprint_checked'],1)
            later = dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=3)
            self.assertEqual(select_batch([item],saved['checked'],saved['attempted'],1,later),[])

    def test_input_repair_never_releases_failures_or_unmatched_checkpoint(self):
        now = dt.datetime.now(dt.timezone.utc); fingerprint=audit_fingerprint(self.item)
        repair={'published_fingerprint':fingerprint,'mutated_fingerprint':'known-bad'}
        attempted={self.item['id']:{'fingerprint':fingerprint,'at':now.isoformat(),
                    'record_fingerprint':audit.record_fingerprint(self.item),'outcome':'completed'}}
        checked={self.item['id']:{'fingerprint':'known-bad'}}
        with patch.object(audit,'SOURCE_INPUT_REPAIRS',{self.item['id']:repair}):
            self.assertEqual(select_batch([self.item],checked,attempted,1,now),[self.item])
            checked[self.item['id']]['fingerprint']='unreviewed-old-check'
            self.assertEqual(select_batch([self.item],checked,attempted,1,now),[])
            checked[self.item['id']]['fingerprint']='known-bad'
            attempted[self.item['id']]['outcome']='evaluation_incomplete'
            self.assertEqual(select_batch([self.item],checked,attempted,1,now+dt.timedelta(days=3)),[])
        attempted[self.item['id']]['outcome']='completed'
        with patch.object(audit,'SOURCE_INPUT_REPAIRS',{}):
            self.assertEqual(select_batch([self.item],checked,attempted,1,now),[])

    def test_exact_input_repairs_follow_fresh_items_before_the_historical_backlog(self):
        now=dt.datetime(2026,12,5,tzinfo=dt.timezone.utc)
        repaired=dict(self.item,country_code='IT')
        fresh=dict(self.item,id='fresh',published_date='2026-12-05')
        backlog=dict(self.item,id='backlog')
        fingerprint=audit_fingerprint(repaired)
        checked={repaired['id']:{'fingerprint':'known-bad'}}
        attempted={repaired['id']:{'fingerprint':fingerprint,'at':now.isoformat(),'outcome':'completed'}}
        with patch.object(audit,'SOURCE_INPUT_REPAIRS',{repaired['id']:{
                'published_fingerprint':fingerprint,'mutated_fingerprint':'known-bad'}}):
            batch=select_batch([backlog,repaired,fresh],checked,attempted,3,now)
        self.assertEqual([x['id'] for x in batch],['fresh',repaired['id'],'backlog'])


if __name__ == "__main__":
    unittest.main()


