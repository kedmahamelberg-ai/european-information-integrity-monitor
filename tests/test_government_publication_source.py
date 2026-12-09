"""Exercise the actual workflow selector; fixtures must not trigger live export."""
import os
from pathlib import Path
import re
import tempfile
import textwrap
import subprocess
import unittest
from unittest.mock import patch


class GovernmentPublicationSourceTests(unittest.TestCase):
    def test_classification_only_checkpoint_uses_saved_export_and_regular_collection_still_uses_live(self):
        workflow=(Path(__file__).resolve().parents[1]/'.github/workflows/government-news.yml').read_text()
        block=workflow.split('      - name: Build public dashboard\n')[1].split('      - uses:')[0]
        script=textwrap.dedent(block.split('        run: |\n')[1])
        self.assertIn("CLASSIFY_ONLY: ${{ inputs.classify_only || github.event_name == 'push' }}",workflow)
        self.assertIn("'data/government_corrections.d/**'",workflow)
        self.assertIn("FRESH_PENDING_ONLY: ${{ inputs.fresh_pending_only || github.event_name == 'push' }}",workflow)
        for value,expected in [('true','--government-only'),('false','--live'),('','--live')]:
            with self.subTest(classify_only=value),tempfile.TemporaryDirectory() as tmp:
                stub=Path(tmp)/'python';out=Path(tmp)/'arguments'
                stub.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$GOV_BUILD_ARGUMENTS"\n');stub.chmod(0o700)
                env={**os.environ,'PATH':tmp,'CLASSIFY_ONLY':value,'GOV_BUILD_ARGUMENTS':str(out)}
                subprocess.run(['/bin/sh','-eu','-c',script],env=env,check=True)
                self.assertEqual(out.read_text(),f'scripts/build_site.py\n{expected}\n')

    def test_source_repairs_with_new_tests_keep_the_saved_government_publication_route(self):
        workflow=(Path(__file__).resolve().parents[1]/'.github/workflows/site.yml').read_text()
        script=textwrap.dedent(re.search(r"python - <<'PY'\n(.*?)\n\s+PY\n",workflow,re.S)[1])
        cases=[
            (['data/government_corrections.json','tests/new-source-fixture.json','tests/test_new.py'],True),
            (['data/government_corrections.d/source-reviewed.json','tests/test_new.py'],True),
            (['data/government_corrections.d/nested/unknown.json'],False),
            (['scripts/government_reviews.py','scripts/collect_government_news.py','tests/test_new.py'],True),
            (['scripts/government_source_evidence.py','config/government_source_evidence_request.json','tests/test_new.py'],True),
            (['scripts/audit_government_sources.py','scripts/publish_government_audit_findings.py','tests/test_new.py'],True),
            (['tests/test_new.py'],True),
            (['apps/dashboard/new-production.js','tests/test_new.py'],False),
            (['data/government_corrections.json','scripts/unknown-production.py'],False),
            ([],False),
        ]
        for paths,expected in cases:
            with self.subTest(paths=paths),tempfile.TemporaryDirectory() as tmp:
                out=Path(tmp)/'output'
                with patch.dict(os.environ,GITHUB_OUTPUT=str(out)),patch('subprocess.check_output',return_value='\n'.join(paths)):
                    exec(compile(script,'site-workflow-selector','exec'),{})
                self.assertEqual(out.read_text(),f'government_only={str(expected).lower()}\n')


if __name__ == '__main__':
    unittest.main()
