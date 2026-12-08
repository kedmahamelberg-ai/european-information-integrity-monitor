"""An explicit viewpoint follow-up preserves its existing same-source copy review."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections, PRIVATE_CHECKPOINT_FIELDS


class FollowupReviewTests(unittest.TestCase):
    def setUp(self):
        self.cases = json.loads((ROOT / 'tests/fixtures/three-native-missing-viewpoints.json').read_text())
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/dec6-georgia-canada-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/dec5-6-five-missing-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/dec4-5-georgia-azerbaijan-luxembourg-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/dec4-azerbaijan-georgia-canada-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/dec4-canada-sweden-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/dec4-kosovo-canada-montenegro-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/nov17-25-canada-china-italy-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/nov11-16-five-country-viewpoints.json').read_text()))
        self.cases.extend(json.loads((ROOT / 'tests/fixtures/oct9-nov10-canada-china-viewpoints.json').read_text()))
        self.reviews = {row['id']: row for row in json.loads((ROOT / 'data/government_corrections.json').read_text())}

    def test_source_repairs_change_only_viewpoints_and_adopt_the_reviewed_native_hash(self):
        for case in self.cases:
            item = copy.deepcopy(case['private_record'])
            item['ai_announcement_attempt'] = {'status':'failed', 'fingerprint':'keep-exact-failed-input'}
            review = self.reviews[item['id']]
            if case.get('retained_general_topic_review'):
                # The public-safe fixture omits private topic evidence, which
                # the retained checkpoint already has from its earlier review.
                item['recovered_topic_evidence'] = copy.deepcopy(review['recovered_topic_evidence'])
            followup = review.get('viewpoint_followup', review)
            expected = copy.deepcopy(item)
            expected.update(viewpoints=followup['viewpoints'], source_text_sha256=followup['source_text_sha256'])
            if 'source_metadata_followup' in review:
                expected.update(review['source_metadata_followup']['metadata_after'])
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item], [review]), ([item['id']], []))
                self.assertEqual(item, expected)
            self.assertEqual(item.get('source_reviewed'), case['private_record'].get('source_reviewed'))
            self.assertFalse(item.get('human_reviewed'))

    def test_an_earlier_bad_copy_is_repaired_before_the_same_source_viewpoint_followup(self):
        for case in self.cases:
            review = self.reviews[case['private_record']['id']]
            if 'viewpoint_followup' not in review:
                continue
            item = copy.deepcopy(case['private_record'])
            item.update(review['copy_before'])
            self.assertEqual(apply_confirmed_corrections([item], [review]), ([item['id']], []))
            for field in review['review_scope']:
                self.assertEqual(item[field], review[field])
            self.assertEqual(item['viewpoints'], review['viewpoint_followup']['viewpoints'])

    def test_a_conflicting_later_step_cannot_partially_apply_the_earlier_copy(self):
        case = self.cases[0]; review = copy.deepcopy(self.reviews[case['private_record']['id']])
        review['viewpoint_followup']['viewpoints_before'] = [{'speaker':'conflicting prior review'}]
        item = copy.deepcopy(case['private_record']); item.update(review['copy_before'])
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))
        self.assertEqual(item, before)

    def test_cross_source_nested_and_signed_followups_are_held_without_weakening_public_privacy(self):
        case = self.cases[0]
        for mutation in ['source', 'id', 'nested', 'signed']:
            review = copy.deepcopy(self.reviews[case['private_record']['id']])
            item = copy.deepcopy(case['private_record'])
            if mutation == 'source': review['viewpoint_followup']['source_url'] += '/changed'
            elif mutation == 'id': review['viewpoint_followup']['id'] = 'another-record'
            elif mutation == 'nested': review['viewpoint_followup']['viewpoint_followup'] = {}
            else: item['human_reviewed'] = True
            item['text'] = 'private retained source'; before = copy.deepcopy(item)
            expected = {key:value for key,value in before.items() if key not in PRIVATE_CHECKPOINT_FIELDS}
            self.assertEqual(apply_confirmed_corrections([item], [review], public=True), ([], [item['id']]))
            self.assertEqual(item, expected)

    def test_unrelated_legacy_replacements_keep_the_existing_last_review_semantics(self):
        case = self.cases[1]; latest = self.reviews[case['private_record']['id']]
        item = copy.deepcopy(case['private_record'])
        discarded = {'id':item['id'], 'review_origin':'source_reviewed_agent', 'copy_only':True}
        self.assertEqual(apply_confirmed_corrections([item], [discarded, latest]), ([item['id']], []))
        self.assertEqual(item['viewpoints'], latest['viewpoints'])


if __name__ == '__main__': unittest.main()
