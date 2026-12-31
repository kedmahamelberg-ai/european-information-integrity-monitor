import json
from pathlib import Path
import unittest

from audit_government_sources import source_reviewed_nonfinding


class BotswanaReview(unittest.TestCase):
    def test_only_exact_reviewed_findings(self):
        fixture = json.loads(Path(__file__).with_name('fixture_botswana_review.json').read_text())
        item = fixture['item']
        for issue in fixture['issues']:
            self.assertTrue(source_reviewed_nonfinding(item, issue))
            self.assertFalse(source_reviewed_nonfinding(dict(item, topics=[]), issue))
            self.assertFalse(source_reviewed_nonfinding(dict(item, url='changed'), issue))
            self.assertFalse(source_reviewed_nonfinding(item, dict(issue, evidence='new evidence')))
