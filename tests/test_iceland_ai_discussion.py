import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from collect_government_news import validate_ai_announcement_output, ModelOutputError
from government_reviews import apply_confirmed_corrections
from government_copy_contract import ai_quote_only_discussion


class IcelandDiscussion(unittest.TestCase):
    def test_discussion_is_not_an_ai_action(self):
        quote='Finally, there was discussion of developments in artificial intelligence and hybrid threats.'
        with self.assertRaisesRegex(ModelOutputError,'evidence_only_discussion'):
            validate_ai_announcement_output(quote,dict(substantive=True,evidence_quote=quote,
                headline='AI discussed',summary='AI discussed.'))
        self.assertFalse(ai_quote_only_discussion('They discussed AI and agreed to fund AI training.'))

    def test_source_pinned_exclusion_preserves_security_and_signed_reviews(self):
        review=json.loads((ROOT/'data/government_corrections.d/2026-12-15-iceland-discussion.json').read_text())[0]
        item=dict(id=review['id'],url=review['source_url'],country_code='IS',
                  title='Samráðsfundur með Samtökum iðnaðarins',published_at='2026-12-15T00:00:00+00:00',
                  source_text_chars=2432,translated_text_chars=2726,classification_status='provisional',
                  topics=['cyber','civil_protection'],ai_announcement=review['ai_announcement_before'])
        for change in (dict(human_reviewed=True),dict(source_revision_pending=True),dict(text='changed')):
            held=dict(item,**change)
            apply_confirmed_corrections([held],[review])
            self.assertEqual(held['ai_announcement']['status'],'included')
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item],[review]),([item['id']],[]))
            self.assertEqual(item['ai_announcement']['status'],'excluded')
            self.assertEqual(item['topics'],['cyber','civil_protection'])

    def test_generic_industrial_wave_is_not_an_ai_measure(self):
        review=json.loads((ROOT/'data/government_corrections.d/2026-12-15-china-industry-list.json').read_text())[0]
        before=dict(review['ai_announcement_before'])
        del before['status']
        with self.assertRaisesRegex(ModelOutputError,'evidence_only_broad_list'):
            validate_ai_announcement_output(review['reviewed_source_text'],dict(substantive=True,**before))

    def test_document_dependencies_use_the_same_distribution_sources(self):
        action=(ROOT/'.github/actions/setup-word-reader/action.yml').read_text()
        self.assertIn('ubuntu.sources',action)
        self.assertIn('Dir::Etc::sourceparts=-',action)
        for op in ('update','install'):
            self.assertIn('sudo apt-get "${apt_opts[@]}" '+op,action)
