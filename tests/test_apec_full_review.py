import json
from pathlib import Path
import unittest

from audit_government_sources import source_reviewed_nonfinding, reconcile_findings


class FullRemarksReview(unittest.TestCase):
    def test_exact_record_and_exact_allegations_only(self):
        fixture = json.loads(Path(__file__).with_name('fixture_apec_full_review.json').read_text())
        item, issues = fixture['item'], fixture['issues']
        self.assertIn('wider AI use in industry', item['english_summary'])
        self.assertEqual(item['ai_announcement']['status'], 'included')
        for issue in issues:
            self.assertTrue(source_reviewed_nonfinding(item, issue))
            self.assertFalse(source_reviewed_nonfinding(item, dict(issue, explanation='Changed')))
            self.assertFalse(source_reviewed_nonfinding(dict(item, english_summary='Changed'), issue))
        other = dict(issues[0], explanation='Independent issue')
        findings = {item['id']: {'status': 'flagged', 'issues': issues + [other]}}
        reconcile_findings(findings, [item])
        self.assertEqual(findings[item['id']]['issues'], [other])
