"""Read-only archive transport retries preserve exact forms, bounds and denial errors."""
import sys,unittest,subprocess,urllib.error
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_government_news as collector

class ArchiveRetryTests(unittest.TestCase):
 def test_spain_retries_the_exact_read_form_after_a_timeout(self):
  failed=SimpleNamespace(returncode=28,stdout=b'',stderr=b'Operation timed out')
  valid=SimpleNamespace(returncode=0,stdout=b'<html>official archive</html>',stderr=b'')
  with patch.object(collector.subprocess,'run',side_effect=[failed,valid]) as run,patch.object(collector.time,'sleep'):
   self.assertIn('official archive',collector.spain_post('https://www.lamoncloa.gob.es/archive',{'__VIEWSTATE':'x+y','page':'2'}))
  self.assertEqual(run.call_args_list[0].kwargs['input'],run.call_args_list[1].kwargs['input'])
  self.assertNotIn('-k',run.call_args.args[0])
 def test_spain_access_denial_is_not_retried(self):
  failed=SimpleNamespace(returncode=22,stdout=b'',stderr=b'curl: (22) The requested URL returned error: 403')
  with patch.object(collector.subprocess,'run',return_value=failed) as run,patch.object(collector.time,'sleep'):
   with self.assertRaises(RuntimeError):collector.spain_post('https://www.lamoncloa.gob.es/archive',{})
  self.assertEqual(run.call_count,1)
 def test_spain_timeout_stops_after_three_attempts(self):
  with patch.object(collector.subprocess,'run',side_effect=subprocess.TimeoutExpired('curl',30)) as run,patch.object(collector.time,'sleep'):
   with self.assertRaises(RuntimeError):collector.spain_post('https://www.lamoncloa.gob.es/archive',{})
  self.assertEqual(run.call_count,3)
 def test_san_marino_ipv4_fallback_keeps_the_full_page_limit(self):
  with patch.object(collector,'fetch',side_effect=TimeoutError),patch.object(collector,'fetch_ipv4',return_value=('url',b'{}')) as fallback:
   collector.fetch_archive_with_route_fallback('https://www.gov.sm/feed?offset=1000',limit=12_000_000,timeout=60)
  fallback.assert_called_once_with('https://www.gov.sm/feed?offset=1000',limit=12_000_000,timeout=60)
