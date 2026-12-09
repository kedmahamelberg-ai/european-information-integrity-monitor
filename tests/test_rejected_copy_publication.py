"""Failed classification must not expose malformed, unaccepted prose."""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import public_government_item


class RejectedCopyPublication(unittest.TestCase):
    def test_source_stub_keeps_identity_and_review_hold(self):
        for error, summary in (
            ('unsupported_generated_copy_artifact', 'The ministers met, -EuropeanSemester,Commission’sAutumnPackage,otherfiles.'),
            ('unsupported_generated_copy_artifact', 'The meeting includes a joint,-languages?'),
            ('http_400_invalid_prompt', 'A new call opens,bringingthetotalabov€350million.'),
        ):
            with self.subTest(error=error, summary=summary):
                item = {'id':'source-id','url':'https://example.test/official',
                        'title':'Official announcement','classification_status':'needs_review',
                        'classification_error':error,'english_summary':summary,
                        'ticker_message':'Unaccepted ticker','human_reviewed':False,
                        'text':'Original official release'}
                before = copy.deepcopy(item)
                public = public_government_item(item)
                self.assertEqual(public['id'], item['id'])
                self.assertEqual(public['url'], item['url'])
                self.assertEqual(public['classification_status'], 'needs_review')
                self.assertNotIn('english_summary', public)
                self.assertNotIn('ticker_message', public)
                self.assertEqual(public_government_item(public), public)
                self.assertEqual(item, before)

    def test_accepted_or_literal_copy_remains(self):
        base = {'id':'id','english_summary':'The title includes a joint,-languages?',
                'classification_status':'needs_review','human_reviewed':False}
        self.assertIn('english_summary', public_government_item({**base,
            'text':'The title includes a joint,-languages?'}))
        self.assertIn('english_summary', public_government_item({**base,
            'human_reviewed':True}))
        self.assertIn('english_summary', public_government_item({**base,
            'classification_status':'provisional'}))


if __name__ == '__main__':
    unittest.main()
