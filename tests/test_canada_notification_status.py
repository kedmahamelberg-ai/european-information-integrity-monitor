import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import notification_issues, copy_fact_issues


class NotificationTests(unittest.TestCase):
    def test_requirements_do_not_confirm_actions(self):
        source = ("Next of kin were notified. CSC policy requires that the police "
                  "and the coroner be notified.")
        fields = {"english_summary": "Police and the coroner were notified."}
        self.assertTrue(copy_fact_issues(source, fields))
        self.assertFalse(notification_issues(source + " The coroner was notified.", fields))
        self.assertFalse(notification_issues(source, {"summary": source}))

    def test_verified_fields_and_preserved_policy(self):
        path = ROOT / "data/government_corrections.d/2026-12-26-canada-notification-status.json"
        for review in json.loads(path.read_text()):
            quote = review["policy_quote"]
            self.assertEqual(len(notification_issues(quote, review["before"])), len(review["before"]))
            self.assertFalse(notification_issues(quote, review["after"]))
            for text in review["after"].values():
                self.assertIn("requires", text)
                self.assertLessEqual(len(text.split()), 45)
