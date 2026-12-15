"""The browser projection retains every record and every rendered/filter field."""
import copy
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from government_display import display_snapshot

class GovernmentDisplayTests(unittest.TestCase):
    def test_complete_ordered_projection_does_not_change_the_full_feed(self):
        rows=[dict(id=str(i),country_code='CN',related=True,topics=['artificial_intelligence'],
            ticker_message='AI policy',english_summary='A source-supported summary.',
            title='Original title',source_reviewed=True, human_reviewed=False,
            source_viewpoint='private research detail '*100) for i in range(6000)]
        original={'as_of':'2026-12-03T14:00:00Z','items':rows}
        before=copy.deepcopy(original); result=display_snapshot(original)
        self.assertEqual(original,before)
        self.assertEqual([x['id'] for x in result['items']],[x['id'] for x in rows])
        self.assertEqual(result['as_of'],original['as_of'])
        self.assertEqual(result['items'][0]['topics'],rows[0]['topics'])
        self.assertEqual(result['items'][0]['english_summary'],rows[0]['english_summary'])
        self.assertTrue(result['items'][0]['source_reviewed'])
        self.assertLess(len(json.dumps(result)),len(json.dumps(original))/2)

    def test_duplicate_ids_fail_instead_of_silently_disappearing(self):
        with self.assertRaises(ValueError):display_snapshot({'items':[{'id':'same'},{'id':'same'}]})

    def test_ai_decision_and_security_fallback_project_once(self):
        security=dict(topics=['artificial_intelligence'],translation_complete=True,
                      classification_status='provisional',english_summary='AI programme')
        included=dict(status='included',headline='Programme',summary='AI programme',evidence_quote='AI')
        rows=[dict(id='civilian',ai_announcement=included),
              dict(security,id='both',ai_announcement=included),
              dict(security,id='legacy'),
              dict(security,id='incidental',ai_announcement={'status':'excluded'}),
              dict(security,id='held',source_revision_pending=True)]
        result=display_snapshot({'items':rows})
        self.assertEqual([x['is_ai_announcement'] for x in result['items']], [True,True,True,False,False])
        self.assertNotIn('ai_announcement',result['items'][0])
