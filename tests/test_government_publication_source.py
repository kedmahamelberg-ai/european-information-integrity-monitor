"""Exercise the actual workflow selector; fixtures must not trigger live export."""
import os
from pathlib import Path
import re
import tempfile
import textwrap
import unittest
from unittest.mock import patch


class GovernmentPublicationSourceTests(unittest.TestCase):
    def test_source_repairs_with_new_tests_keep_the_saved_government_publication_route(self):
        workflow=(Path(__file__).resolve().parents[1]/'.github/workflows/site.yml').read_text()
        script=textwrap.dedent(re.search(r"python - <<'PY'\n(.*?)\n\s+PY\n",workflow,re.S)[1])
        cases=[
            (['data/government_corrections.json','tests/new-source-fixture.json','tests/test_new.py'],True),
            (['scripts/government_reviews.py','scripts/collect_government_news.py','tests/test_new.py'],True),
            (['scripts/government_source_evidence.py','config/government_source_evidence_request.json','tests/test_new.py'],True),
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
