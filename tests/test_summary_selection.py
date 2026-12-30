import json
import os
import unittest
from unittest.mock import patch

import collect_government_news as collector


class SummarySelection(unittest.TestCase):
    def test_summary_request_and_replay_protection(self):
        for english in (False, True):
            with self.subTest(english=english), patch.dict(os.environ, {'OPENAI_API_KEY':'offline'}), \
                    patch.object(collector.urllib.request, 'urlopen', side_effect=AssertionError('offline')) as send:
                with self.assertRaisesRegex(AssertionError, 'offline'):
                    collector.ask_openai('Source.', False, summary_only=True, english_source_summary=english)
                request = json.loads(send.call_args.args[0].data)
                prompt = request['input'][0]['content']
                self.assertIn('representative appointments', prompt)
                self.assertIn('main benefit and eligibility', prompt)
                self.assertIn('If over 45', prompt)
                self.assertEqual(request['input'][1]['content'], 'Source.')
                self.assertEqual(send.call_count, 1)
        source = 'Original text.'
        key = collector.publisher_english_summary_key(source)
        cache = {key: {'pending': True}}
        with patch.object(collector, 'ask_openai', side_effect=AssertionError('replay')):
            with self.assertRaises(collector.ModelOutputError):
                collector.summarize_publisher_english(source, cache)
            self.assertEqual(cache, {key: {'pending': True}})
