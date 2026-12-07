"""Verify the omitted intermediate, full chain and exact official-host scope."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import government_tls as tls
import collect_government_news as collector
import government_source_evidence as evidence


def verification_tool():
    # macOS also ships LibreSSL without hostname-verification CLI options.
    # Use an existing capable OpenSSL; never install a tool for the test.
    for candidate in [shutil.which('openssl'),'/opt/homebrew/opt/openssl@3/bin/openssl']:
        if not candidate or not Path(candidate).is_file():
            continue
        result=subprocess.run([candidate,'verify','-help'],capture_output=True,text=True)
        if all(flag in result.stdout+result.stderr for flag in ['verify_hostname','no-CAstore','no-CApath']):
            return candidate
    return None


OPENSSL=verification_tool()


class MoldovaTLSTests(unittest.TestCase):
    def tearDown(self):
        tls.moldova_context.cache_clear()

    def test_scoped_context_keeps_hostname_full_chain_and_expiry_validation(self):
        context=tls.official_tls_context('https://gov.md/ro/categorii-noutati/comunicate-de-presa')
        self.assertEqual(context.verify_mode,ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertFalse(context.verify_flags & getattr(ssl,'VERIFY_X509_PARTIAL_CHAIN',0))
        self.assertIs(context,tls.official_tls_context('https://www.gov.md/'))
        for url in ['https://gov.md.example.test/','https://departmentofinformation.gov.mt/',
                    'http://gov.md/','https://www.admin.ch/']:
            self.assertIsNone(tls.official_tls_context(url))
        self.assertEqual(hashlib.sha256(ssl.PEM_cert_to_DER_cert(tls.INTERMEDIATE.read_text())).hexdigest(),
                         tls.INTERMEDIATE_SHA256)

    def test_changed_intermediate_fails_before_creating_a_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'changed.pem';path.write_text(ssl.DER_cert_to_PEM_cert(b'not the reviewed certificate'))
            tls.moldova_context.cache_clear()
            with patch.object(tls,'INTERMEDIATE',path),patch.object(ssl,'create_default_context') as context:
                with self.assertRaisesRegex(RuntimeError,'certificate changed'):tls.moldova_context()
            context.assert_not_called()

    def test_actual_fetch_uses_full_verification_without_changing_other_sources(self):
        for url,scoped in [('https://gov.md/ro/test',True),('https://example.test/test',False)]:
            response=MagicMock();response.status=200;response.headers={};response.read.return_value=b'complete';response.geturl.return_value=url
            with patch.object(collector.urllib.request,'urlopen') as request,patch.object(collector.subprocess,'run') as curl:
                request.return_value.__enter__.return_value=response
                self.assertEqual(collector._fetch_once(url),(url,b'complete'))
            self.assertEqual('context' in request.call_args.kwargs,scoped)
            if scoped:self.assertTrue(request.call_args.kwargs['context'].check_hostname)
            curl.assert_not_called()

    @unittest.skipUnless(OPENSSL,'A capable existing OpenSSL is required for offline chain verification')
    def test_captured_leaf_requires_the_missing_intermediate_and_a_trusted_root(self):
        root=ROOT/'tests/fixtures/certum-trusted-root-2018.pem'
        leaf=ROOT/'tests/fixtures/moldova-gov-leaf-2026-12-07.pem'
        self.assertEqual(hashlib.sha256(ssl.PEM_cert_to_DER_cert(root.read_text())).hexdigest(),
                         'fe7696573855773e37a95e7ad4d9cc96c30157c15d31765ba9b15704e1ae78fd')
        when=int(dt.datetime(2026,12,7,17,17,tzinfo=dt.timezone.utc).timestamp())
        def verify(*,intermediate=True,hostname='gov.md',at=when,ca=root):
            cmd=[OPENSSL,'verify','-no-CApath','-no-CAstore','-CAfile',str(ca),'-attime',str(at),
                 '-purpose','sslserver','-verify_hostname',hostname]
            if intermediate:cmd+=['-untrusted',str(tls.INTERMEDIATE)]
            return subprocess.run([*cmd,str(leaf)],capture_output=True,text=True)
        self.assertNotEqual(verify(intermediate=False).returncode,0)
        self.assertEqual(verify().returncode,0)
        self.assertEqual(verify(hostname='www.gov.md').returncode,0)
        self.assertNotEqual(verify(hostname='unrelated.example').returncode,0)
        expired=int(dt.datetime(2028,1,1,tzinfo=dt.timezone.utc).timestamp())
        result=verify(at=expired);self.assertNotEqual(result.returncode,0)
        self.assertIn('expired',result.stderr.lower())
        # Loading an intermediate alone is not permission to stop the chain there.
        self.assertNotEqual(verify(ca=tls.INTERMEDIATE).returncode,0)

    def test_moldova_source_only_request_stays_bounded_and_never_uses_malta_route(self):
        item={'id':'10173249fd379c405ff4','country_code':'MD',
              'url':'https://gov.md/ro/comunicate-de-presa/exact-release','title':'Exact official title'}
        self.assertEqual(evidence.build_plan({'items':[item]},item['id'])['items'],[item])
        for url in ['https://gov.md.example.test/ro/comunicate-de-presa/exact-release',
                    'https://gov.md/ro/comunicate-de-presa/exact-release?redirect=private']:
            with self.assertRaises(ValueError):evidence.build_plan({'items':[{**item,'url':url}]},item['id'])
        workflow=(ROOT/'.github/workflows/government-source-audit.yml').read_text()
        capture=workflow.split('  source_capture:\n')[1]
        self.assertIn("steps.source_plan.outputs.needs_malta == 'true'",capture)
        self.assertNotIn('OPENAI_API_KEY',capture)
        self.assertIn('group: pages',capture)
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'output'
            with patch.dict(os.environ,GITHUB_OUTPUT=str(output)):
                self.assertEqual(evidence.main(['--ids',item['id'],'--plan',
                    '--plan-file',str(Path(tmp)/'plan.json')],snapshot_loader=lambda:{'items':[item]}),0)
            self.assertEqual(output.read_text(),'needs_malta=false\n')
