import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import government_source_evidence as evidence
import audit_government_sources as audit
import collect_government_news as collector


def item(number=1):
    return {'id':f'{number:020x}', 'country_code':'MT',
            'url':f'https://departmentofinformation.gov.mt/press-release/2026/pr{260000+number}',
            'title':'Exact official title', 'published_at':'2026-12-07T10:00:00+00:00',
            'classification_status':'provisional', 'topics':[], 'roles':[],
            'english_summary':'Retained summary.', 'ai_announcement':{'status':'excluded'},
            'source_text_chars':80, 'translated_text_chars':90}


SOURCE = 'The complete original names The Malta Trust Foundation. Its actual ending is retained.'


class GovernmentSourceEvidenceTests(unittest.TestCase):
    def test_only_exact_reviewed_san_marino_documents_can_be_captured_without_releasing_hold(self):
        repair=json.loads((ROOT/'data/government_document_repairs.json').read_text())[0]
        from government_pdf_sources import POLICY
        record={'id':repair['id'],'url':repair['source_url'],'country_code':'SM',
                'source_documents':repair['documents'],'source_extraction_version':POLICY,
                'source_text_sha256':hashlib.sha256(SOURCE.encode()).hexdigest(),
                'classification_status':'needs_review','classification_error':'unsupported_generated_copy_artifact'}
        snapshot={'items':[record]};before=copy.deepcopy(snapshot)
        self.assertEqual(evidence.build_plan(snapshot,record['id'])['items'],[record])
        for field,value in [('id','1'*20),('url',record['url'].replace('7fa599e1','8fa599e1')),
                            ('source_documents',[]),('source_extraction_version','unreviewed')]:
            self.assertFalse(evidence.allowed_item({**record,field:value}))
        with tempfile.TemporaryDirectory() as tmp,patch.object(collector,'ask_openai') as provider:
            args=['--ids',record['id'],'--plan-file',str(Path(tmp)/'plan.json'),'--output',str(Path(tmp)/'source.json')]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evidence.main(args+['--plan'],snapshot_loader=lambda:snapshot),0)
                self.assertEqual(evidence.main(args,reader=lambda r:SOURCE),0)
            report=json.loads((Path(tmp)/'source.json').read_text())
            self.assertEqual(report['model_calls_for_capture'],0)
            self.assertEqual(report['records'][record['id']]['source_text_sha256'],record['source_text_sha256'])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evidence.main(args,reader=lambda r:SOURCE+' different platform text'),1)
            self.assertIn('differs from the held input',json.loads((Path(tmp)/'source.json').read_text())['source_access_failures'][0]['error'])
        provider.assert_not_called();self.assertEqual(snapshot,before)

    def test_exact_saved_official_ids_only_no_arbitrary_fetch_targets(self):
        snapshot={'as_of':'2026-12-07T14:00:00Z','items':[item()]}
        original=copy.deepcopy(snapshot)
        self.assertEqual(evidence.build_plan(snapshot,item()['id'])['items'],[item()])
        for ids in ['', 'x', item()['id']+','+item()['id'], ','.join(f'{i:020x}' for i in range(4))]:
            with self.assertRaises(ValueError):evidence.build_plan(snapshot,ids)
        for change in [{'country_code':'CN'},{'url':'https://example.test/press-release/2026/pr260001'},
                       {'url':'https://departmentofinformation.gov.mt@127.0.0.1/press-release/2026/pr260001'},
                       {'url':'https://departmentofinformation.gov.mt/press-release/2026/pr260001?redirect=local'}]:
            with self.assertRaises(ValueError):evidence.build_plan({'items':[{**item(),**change}]},item()['id'])
        self.assertEqual(snapshot,original)

    def test_complete_source_and_saved_copy_are_hash_bound_not_approved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'source.json';record=item();before=copy.deepcopy(record)
            self.assertTrue(evidence.retain_source_evidence(record,SOURCE,output=path))
            result=json.loads(path.read_text())['records'][record['id']]
            self.assertEqual(result['source_text'],SOURCE)
            self.assertEqual(result['source_text_sha256'],hashlib.sha256(SOURCE.encode()).hexdigest())
            self.assertEqual(result['saved_record'],before)
            self.assertFalse(result['source_audit_pass_claimed'])
            self.assertEqual(record,before)

    def test_capture_is_bounded_and_never_truncates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'source.json'
            for n in range(1,4):self.assertTrue(evidence.retain_source_evidence(item(n),SOURCE,output=path))
            self.assertFalse(evidence.retain_source_evidence(item(4),SOURCE,output=path))
            before=path.read_bytes()
            for value in ['', 'short', 'x'*(evidence.MAX_SOURCE_CHARS+1)]:
                with self.assertRaises(ValueError):evidence.retain_source_evidence(item(),value,output=path)
            self.assertEqual(path.read_bytes(),before)

    def test_repository_request_can_capture_without_dispatch_or_model_access(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{},clear=True):
            request=Path(tmp)/'request.json'
            request.write_text(json.dumps({'version':1,'source_only':True,'ids':[item()['id']]}))
            args=['--request-file',str(request),'--plan-file',str(Path(tmp)/'plan.json'),
                  '--output',str(Path(tmp)/'source.json')]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evidence.main(args+['--plan'],snapshot_loader=lambda:{'items':[item()]}),0)
                self.assertEqual(evidence.main(args,reader=lambda record:SOURCE),0)
            self.assertEqual(json.loads((Path(tmp)/'source.json').read_text())['model_calls_for_capture'],0)
            request.write_text(json.dumps({'version':1,'source_only':False,'ids':[item()['id']]}))
            with self.assertRaises(ValueError):evidence.main(args+['--plan'])

    def test_source_only_mode_needs_no_model_key_or_state_change(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{},clear=True):
            args=['--ids',item()['id'],'--plan-file',str(Path(tmp)/'plan.json'),
                  '--output',str(Path(tmp)/'source.json')]
            snapshot={'as_of':'2026-12-07T14:00:00Z','items':[item()]};before=copy.deepcopy(snapshot)
            with (patch.object(collector,'ask_openai',side_effect=AssertionError('no provider')) as provider,
                  patch.object(audit,'audit_model',side_effect=AssertionError('no model')) as model,
                  contextlib.redirect_stdout(io.StringIO())):
                self.assertEqual(evidence.main(args+['--plan'],snapshot_loader=lambda:snapshot),0)
                def reader(record):
                    record['full_source_url']=record['url']
                    return SOURCE
                self.assertEqual(evidence.main(args,reader=reader),0)
            provider.assert_not_called();model.assert_not_called()
            self.assertEqual(snapshot,before)
            report=json.loads((Path(tmp)/'source.json').read_text())
            self.assertEqual(report['model_calls_for_capture'],0)
            self.assertEqual(report['records'][item()['id']]['source_text'],SOURCE)

    def test_ordinary_audit_retains_already_fetched_source_without_a_second_request(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,
                GOVERNMENT_AUDIT_SOURCE_EVIDENCE=str(Path(tmp)/'source.json')):
            record=item();before=copy.deepcopy(record)
            with patch.object(audit,'article_text',return_value=SOURCE) as reader, \
                 patch.object(audit,'audit_model',return_value=[]) as model:
                self.assertEqual(audit.audit_one(record),[])
            reader.assert_called_once();model.assert_called_once()
            self.assertEqual(model.call_args.args[0],SOURCE)
            self.assertEqual(record,before)
            self.assertEqual(json.loads((Path(tmp)/'source.json').read_text())['records'][record['id']]['source_text'],SOURCE)

    def test_capture_does_not_change_the_pinned_audit_policy_or_failed_input_holds(self):
        import government_audit_backfill as backfill
        profile=json.loads((ROOT/'config/government_source_audit_backfill.json').read_text())
        self.assertEqual(backfill.policy_hash(),profile['policy_sha256'])
        record=item();fingerprint=audit.audit_fingerprint(record)
        previous={'outcome':'evaluation_incomplete','record_fingerprint':audit.record_fingerprint(record)}
        finding={'status':'evaluation_incomplete'}
        with tempfile.TemporaryDirectory() as tmp:
            evidence.retain_source_evidence(record,SOURCE,output=Path(tmp)/'source.json')
        self.assertEqual(audit.audit_fingerprint(record),fingerprint)
        self.assertTrue(audit.held_model_input(record,previous,finding))

    def test_capture_job_has_no_provider_key_and_uses_the_existing_publication_lock(self):
        workflow=(ROOT/'.github/workflows/government-source-audit.yml').read_text()
        capture=workflow.split('  source_capture:\n')[1]
        self.assertNotIn('OPENAI_API_KEY',capture)
        self.assertNotIn('government_audit_backfill.py',capture)
        self.assertIn('group: pages',capture)
        self.assertIn('cancel-in-progress: false',capture)
        self.assertIn('retention-days: 7',capture)
        self.assertIn('paths: ["config/government_source_evidence_request.json"]',workflow)
        audit_condition=workflow.split('  audit:\n')[1].split('    concurrency:')[0]
        self.assertNotIn("github.event_name == 'push'",audit_condition)


if __name__ == '__main__':unittest.main()
