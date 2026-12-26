import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import group_scope_issues


class GroupScopeTests(unittest.TestCase):
    def test_distinct_actors_and_institutions(self):
        sources = {
            '7008': 'hét országos közgyűjtemény. A múzeumok, valamint az Országos Széchényi Könyvtár',
            'adb4': 'министрлер келісімге қол қойды. Бұдан бөлек, екі институт консорциум құру туралы келісімге қол қойды.',
        }
        for row in json.loads((ROOT / 'data/government_corrections.d/2026-12-26-group-scope.json').read_text()):
            source = sources[row['id'][:4]]
            self.assertTrue(group_scope_issues(source, row['copy_before']))
            self.assertFalse(group_scope_issues(source, {k: row[k] for k in row['review_scope']}))
            self.assertFalse(group_scope_issues('Unrelated release', row['copy_before']))
