"""Official links remain human-readable while HTTP requests use ASCII URLs."""
import ast
from pathlib import Path
import ssl
import subprocess
import sys
import unittest
from unittest.mock import patch
import urllib.error
import urllib.parse
import urllib.request


ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from government_tls import official_tls_context
tree=ast.parse((ROOT/"scripts/collect_government_news.py").read_text())
names={"transport_url","_fetch_once","fetch_ipv4","fetch_archive_with_route_fallback"}
nodes=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in names]
scope={"urllib":urllib,"ssl":ssl,"subprocess":subprocess,"UA":"test-agent",
       "official_tls_context":official_tls_context}
exec(compile(ast.Module(body=nodes,type_ignores=[]),"<government-transport>","exec"),scope)


class GovernmentTransportURLTests(unittest.TestCase):
    def test_archive_fallback_preserves_the_exact_official_url(self):
        url = 'https://nk.gov.az/az/xeberler/matbuat-xidmatinin-malumati'
        with patch.dict(scope, fetch=lambda *a,**k: (_ for _ in ()).throw(TimeoutError()),
                        fetch_ipv4=lambda source,**k: (source,b'official archive')):
            self.assertEqual(scope['fetch_archive_with_route_fallback'](url),
                             (url,b'official archive'))

    def test_misdirected_bulgaria_request_retries_exact_archive_over_ipv4(self):
        url = "https://www.gov.bg/bg/prestsentar/novini?page=2"
        def misdirected(*args, **kwargs):
            raise urllib.error.HTTPError(url, 421, "Misdirected Request", {}, None)
        with patch.dict(scope, fetch=misdirected, fetch_ipv4=lambda url, **kwargs: (url, b"archive")):
            self.assertEqual(scope["fetch_archive_with_route_fallback"](url), (url, b"archive"))

    def test_archive_fallback_does_not_bypass_access_or_missing_source_errors(self):
        url = 'https://www.gov.me/vijesti?page=1&sort=published_at&tags=239'
        error = urllib.error.HTTPError(url,403,'Forbidden',{},None)
        with patch.dict(scope, fetch=lambda *a,**k: (_ for _ in ()).throw(error)):
            with self.assertRaises(urllib.error.HTTPError):
                scope['fetch_archive_with_route_fallback'](url)

    def test_unicode_path_and_query_are_encoded_once(self):
        source="https://www.gouv.mc/actualites/communiqué-ᵉ?topic=é&lang=fr#section"
        request=scope["transport_url"](source)
        self.assertEqual(request,"https://www.gouv.mc/actualites/communiqu%C3%A9-%E1%B5%89?topic=%C3%A9&lang=fr")
        self.assertEqual(scope["transport_url"](request),request)
        self.assertTrue(request.isascii())

    def test_unicode_hostname_uses_idna(self):
        self.assertEqual(scope["transport_url"]("https://münchen.example/étude"),
                         "https://xn--mnchen-3ya.example/%C3%A9tude")

    def test_fetch_uses_encoded_request_but_preserves_source_url(self):
        source="https://www.gouv.mc/actualites/communiqué-ᵉ"
        class Response:
            status=200
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def geturl(self):return source
            def read(self,limit):return b"official article"
        def urlopen(req,timeout):
            self.assertTrue(req.selector.isascii())
            self.assertIn("%E1%B5%89",req.selector)
            return Response()
        with patch.object(urllib.request,"urlopen",side_effect=urlopen):
            final,body=scope["_fetch_once"](source)
        self.assertEqual((final,body),(source,b"official article"))

    def test_bad_url_is_rejected_before_request(self):
        with self.assertRaises(ValueError):scope["transport_url"]("/actualites/relative")


if __name__=="__main__":unittest.main()
