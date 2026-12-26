import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import armenian_english_release, apply_confirmed_corrections, source_evidence_fingerprint


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class ArmeniaSummaryTests(unittest.TestCase):
    def test_publisher_route(self):
        item = dict(country_code='AM', url='https://www.primeminister.am/en/press-release/item/2026/12/24/meeting/')
        self.assertTrue(armenian_english_release(item))
        for other in (dict(country_code='CA'), dict(source_language='hy'),
                      dict(url=item['url'].replace('/en/', '/hy/')),
                      dict(url=item['url'].replace('.am/', '.am.example/'))):
            self.assertFalse(armenian_english_release(dict(item, **other)))

    def test_legacy_replay_requires_original(self):
        pin = json.loads((ROOT / 'data/government_corrections.d/2026-12-26-armenia-english-summary.json').read_text())[0]
        source = 'A meeting was held. ' * 25
        request = {'input': [{'role': 'user', 'content': source}]}
        rejected = {'short_english_summary': 'word ' * 46}
        sha = hashlib.sha256(source.encode()).hexdigest()
        diag = dict(stage='summary', source_text=source, source_sha256=sha, request=request,
                    request_sha256=digest(request), rejected_output=rejected,
                    copy_issues=[dict(field='short_english_summary', artifact='summary_exceeds_45_words')])
        item = dict(pin['reviewed_identity'], country_code='AM', id=pin['id'], text=source,
                    english_translation=source, classification_diagnostics=diag,
                    classification_status='needs_review', classification_error='unsupported_generated_copy_artifact')
        pin.update(reviewed_native_sha256=sha, reviewed_translation_sha256=sha,
                   rejected_request_sha256=digest(request), rejected_response_sha256=digest(rejected),
                   english_summary='A meeting was held.', source_evidence_fingerprint=source_evidence_fingerprint(item))
        for changes in (dict(human_reviewed=True), dict(source_revision_pending=True),
                        dict(text='revision'), dict(source_language='hy')):
            self.assertEqual(apply_confirmed_corrections([dict(item, **changes)], [pin]), ([], [item['id']]))
        expected = dict(item, english_summary=pin['english_summary'])
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item], [pin]), ([item['id']], []))
            self.assertEqual(item, expected)
