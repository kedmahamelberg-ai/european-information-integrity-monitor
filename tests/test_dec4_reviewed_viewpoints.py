"""Preserve the earlier topic/copy repairs while restoring four native positions."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from government_reviews import apply_confirmed_corrections


class Dec4ReviewedViewpointsTests(unittest.TestCase):
    def setUp(self):
        self.cases=json.loads((ROOT/'tests/fixtures/dec4-azerbaijan-georgia-canada-viewpoints.json').read_text())
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/dec4-canada-sweden-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/dec4-kosovo-canada-montenegro-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/nov17-25-canada-china-italy-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/nov11-16-five-country-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/oct9-nov10-canada-china-viewpoints.json').read_text()))
        self.reviews={r['id']:r for r in json.loads((ROOT/'data/government_corrections.json').read_text())}

    def test_existing_topic_review_retains_every_original_field_and_review_date(self):
        case=next(c for c in self.cases if c.get('retained_general_topic_review'))
        review=self.reviews[case['private_record']['id']]
        original={k:v for k,v in review.items() if k not in {
            'viewpoints','viewpoint_structure','reviewed_identity','viewpoint_source_review'}}
        digest=hashlib.sha256(json.dumps(original,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.assertEqual(digest,case['prior_general_review_sha256'])
        item=copy.deepcopy(case['private_record'])
        item['recovered_topic_evidence']=copy.deepcopy(review['recovered_topic_evidence'])
        item['ai_announcement_attempt']={'status':'failed','fingerprint':'preserve-existing-input'}
        expected=copy.deepcopy(item);expected['viewpoints']=review['viewpoints']
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item],[review]),([item['id']],[]))
            self.assertEqual(item,expected)
        self.assertEqual(item['topics'],['energy','diplomacy_alliances'])

    def test_native_quote_proof_and_scope_are_bound_to_each_reviewed_source(self):
        for case in self.cases:
            review=self.reviews[case['private_record']['id']]
            proof=review.get('viewpoint_followup',review.get('viewpoint_source_review',review))
            self.assertEqual(proof['reviewed_source_sha256'],case['source_sha256'])
            self.assertEqual(proof['reviewed_identity']['url'],case['private_record']['url'])
            self.assertEqual(proof['viewpoints'],review.get('viewpoints',proof['viewpoints']))
            quote=proof['viewpoints'][0]['evidence_quote']
            self.assertLessEqual(len(quote.split()),25)
            self.assertEqual(hashlib.sha256(quote.encode()).hexdigest(),proof['reviewed_quote_sha256'])

    def test_existing_media_advisory_review_keeps_every_prior_field_and_date(self):
        case=next(c for c in self.cases if c.get('retained_general_source_review'))
        review=self.reviews[case['private_record']['id']]
        original={k:v for k,v in review.items() if k not in {
            'viewpoints','viewpoint_structure','reviewed_identity','viewpoint_source_review'}}
        digest=hashlib.sha256(json.dumps(original,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.assertEqual(digest,case['prior_general_review_sha256'])
        item=copy.deepcopy(case['private_record'])
        item['ai_announcement_attempt']={'status':'failed','fingerprint':'preserve-existing-input'}
        expected=copy.deepcopy(item);expected['viewpoints']=review['viewpoints']
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item],[review]),([item['id']],[]))
            self.assertEqual(item,expected)
        self.assertIn('scheduled to update the media',item['english_summary'])

    def test_signed_or_changed_source_cannot_receive_any_part_of_these_reviews(self):
        for case in self.cases:
            review=self.reviews[case['private_record']['id']]
            for change in ['signed','source']:
                item=copy.deepcopy(case['private_record'])
                if change=='signed':item['human_reviewed']=True
                else:item['source_text_sha256']='f'*64
                before=copy.deepcopy(item)
                self.assertEqual(apply_confirmed_corrections([item],[review]),([],[item['id']]))
                self.assertEqual(item,before)


if __name__=='__main__':unittest.main()
