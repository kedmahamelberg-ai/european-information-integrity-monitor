"""Publication checks for the actual December 7 malformed-summary shapes."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as c
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections


class GovernmentSummaryIntegrityTests(unittest.TestCase):
    def test_collapsed_actual_source_phrases_are_held_not_guessed(self):
        for source, broken in [
            ('The project is Project Renovator.', 'NATO funds ProjectRenovator.'),
            ('Targets include recycling by 2030.', 'The target is recyclingby2030.'),
            ('The death occurred on 11 April 2026.', 'He died on11April2026.'),
            ('Croatian Bishops’ Conference will participate.', 'Croatian Bishops’Conference will participate.'),
            ('Temporary board appointments are proposed.', 'The government proposed boardappointments.'),
            ('Support came from The Malta Trust Foundation.', 'Support came from MaltaTrustFoundation.'),
        ]:
            with self.subTest(broken=broken):
                self.assertTrue(unsupported_copy_artifacts(source, {'english_summary': broken}))
                self.assertFalse(unsupported_copy_artifacts(source, {'english_summary': source}))
        self.assertFalse(unsupported_copy_artifacts('PowerPoint is the literal source name.',
                                                  {'english_summary': 'PowerPoint is available.'}))
        self.assertFalse(unsupported_copy_artifacts('A well-known national plan.',
                                                  {'english_summary': 'A well-known national plan.'}))
        self.assertFalse(unsupported_copy_artifacts('An ordinary meeting.',
                                                  {'english_summary': 'International cooperation continues.'}))

    def test_pipe_underscore_and_cyrillic_corruption_respect_literal_sources(self):
        for broken in ['Peace on Ukraine’s_terms.', 'A second,-federal-law-based,||||',
                       'Entryintoфорceawaitsdomesticapprovals.',
                       'The contributions go to two offices and,,нее.',
                       'New fuel prices apply.ನ್ನಡ']:
            self.assertTrue(unsupported_copy_artifacts('The complete official source.',
                                                       {'short_english_summary': broken}))
            self.assertFalse(unsupported_copy_artifacts(broken,
                                                        {'short_english_summary': broken}))
        self.assertFalse(unsupported_copy_artifacts('The source quotes Київ by its native name.',
                                                   {'english_summary':'The original name is Київ.'}))
        for text in ['Sweden serves as NATO framework nation in.',
                     'The UK supports Ukraine in defence of;']:
            self.assertTrue(unsupported_copy_artifacts('A complete source.', {'ticker_message':text}))
        self.assertFalse(unsupported_copy_artifacts('The minister announced participation.',
                                                   {'ticker_message':'The ministry opts in.'}))
        self.assertFalse(unsupported_copy_artifacts('The source quotes ಕನ್ನಡ.',
                                                   {'ticker_message':'The quoted name is ಕನ್ನಡ.'}))

    def test_unfinished_long_summary_is_not_a_published_success(self):
        self.assertTrue(unsupported_copy_artifacts(
            'The talks covered expanding Georgian agricultural exports.',
            {'english_summary':'The talks covered cooperation and expanding Georgian.'}))
        self.assertFalse(unsupported_copy_artifacts(
            'The talks covered expanding Georgian agricultural exports.',
            {'english_summary':'The talks covered expanding Georgian agricultural exports.'}))
        broken=('On 7 December 2026, the UN Human Rights Council unanimously approved Einar Gunnarsson, '
                'nominated by WEOG, as a Vice-President for 2027. He takes office at the start of 2027. '
                'Iceland’s Council priorities for 2025–2027 include women’s and girls’ rights, children’s '
                'rights, LGBTQ+ rights, and linksages')
        source='The complete source also describes links between environmental issues and human rights.'
        self.assertTrue(unsupported_copy_artifacts(source, {'english_summary': broken}))
        self.assertFalse(unsupported_copy_artifacts(source, {'english_summary':
            'Einar Gunnarsson was elected a vice-president for 2027.'}))

    def test_provider_corruption_is_held_without_automatic_replay(self):
        from test_government_topic_contract import TopicContractTests
        fixture=TopicContractTests()
        for source, broken in [('A complete source.', 'A second,-federal-law-based,||||'),
                               ('The source names Project Renovator.', 'ProjectRenovator will continue.'),
                               ('The complete source describes tax-loan negotiations.',
                                'The government considered a loan; the source does notReport?')]:
            with patch.dict(os.environ, OPENAI_API_KEY='test'), fixture.call_classifier(
                    {'short_english_summary': broken}) as request:
                with self.assertRaisesRegex(c.ModelOutputError, 'unsupported_generated_copy_artifact'):
                    c.ask_openai(source, False, summary_only=True)
            self.assertEqual(request.call_count, 1)

    def test_incomplete_reporting_fragments_do_not_ban_complete_uncertainty_or_literal_names(self):
        for value in ['The source does notReport?', 'The article does not state.',
                      'The statement did notSpecify?', 'The text does not provide;']:
            self.assertTrue(unsupported_copy_artifacts('A complete original.', {'english_summary':value}))
            self.assertFalse(unsupported_copy_artifacts(value, {'english_summary':value}))
        for value in ['The source does not confirm that the agreement was signed.',
                      'DoNotPay and PowerPoint are named products.']:
            self.assertFalse(unsupported_copy_artifacts('A complete original.', {'english_summary':value}))

    def test_recovered_ME_copy_repair_preserves_classification_source_identity_and_private_holds(self):
        case=json.loads((ROOT/'tests/fixtures/me-recovered-summary-fragment.json').read_text())
        review=next(x for x in json.loads((ROOT/'data/government_corrections.json').read_text())
                    if x['id']==case['private_record']['id'])
        item=copy.deepcopy(case['private_record'])
        item['ai_announcement_attempt']={'status':'failed','fingerprint':'preserve-exact-input'}
        before=copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item],[review]),([item['id']],[]))
        changed={k for k in set(item)|set(before) if item.get(k)!=before.get(k)}
        self.assertEqual(changed,{'english_summary','source_text_sha256'})
        self.assertEqual(item['source_text_sha256'],case['source_sha256'])
        self.assertEqual(item['ai_announcement_attempt'],before['ai_announcement_attempt'])
        self.assertLessEqual(len(item['english_summary'].split()),45)
        self.assertFalse(unsupported_copy_artifacts('',{'english_summary':item['english_summary']}))
        repaired=copy.deepcopy(item);apply_confirmed_corrections([item],[review]);self.assertEqual(item,repaired)
        signed={**before,'human_reviewed':True};expected=copy.deepcopy(signed)
        self.assertEqual(apply_confirmed_corrections([signed],[review]),([], [item['id']]))
        self.assertEqual(signed,expected)

    def test_reviewed_repairs_change_only_bound_copy_and_keep_private_holds(self):
        corrections=[x for x in json.loads((ROOT/'data/government_corrections.json').read_text())
                     if x.get('review_note','').startswith('December 7 afternoon summary-integrity repair:')]
        self.assertEqual(len(corrections), 12)
        fixtures=json.loads((ROOT/'tests/fixtures/dec7_afternoon_summary_sources.json').read_text())
        self.assertEqual(set(fixtures), {x['id'] for x in corrections})
        for correction in corrections:
            # This fixture exercises the original copy-only contract. The
            # complete same-source follow-up is covered with retained records
            # in test_government_followup_reviews.
            correction = {k:v for k,v in correction.items() if k != 'viewpoint_followup'}
            source=fixtures[correction['id']]
            self.assertEqual(hashlib.sha256(source['complete_source'].encode()).hexdigest(),
                             correction['reviewed_source_sha256'])
            self.assertEqual(source['source_url'],correction['source_url'])
            old={**correction['reviewed_identity'], 'id':correction['id'],
                 'english_summary':'Retained summary.',
                 **correction['copy_before'], 'classification_status':'provisional',
                 'topics':['energy'], 'roles':[], 'ai_announcement':{'status':'excluded'},
                 'ai_announcement_attempt':{'status':'failed','source':'retained exact seed'},
                 'translation_checkpoint':{'held':{'pending':True}}}
            before=copy.deepcopy(old)
            self.assertEqual(apply_confirmed_corrections([old],[correction]),([old['id']],[]))
            changed={k for k in set(old)|set(before) if old.get(k)!=before.get(k)}
            self.assertEqual(changed, set(correction['review_scope']) | {'source_text_sha256'})
            self.assertLessEqual(len(old['english_summary'].split()),45)
            again=copy.deepcopy(old)
            apply_confirmed_corrections([old],[correction])
            self.assertEqual(old,again)
            signed={**before,'human_reviewed':True}; expected=copy.deepcopy(signed)
            apply_confirmed_corrections([signed],[correction]);self.assertEqual(signed,expected)
            revised={**before,next(iter(correction['copy_before'])):'A later independently changed copy field.'}
            expected=copy.deepcopy(revised)
            apply_confirmed_corrections([revised],[correction]);self.assertEqual(revised,expected)


if __name__ == '__main__':
    unittest.main()
