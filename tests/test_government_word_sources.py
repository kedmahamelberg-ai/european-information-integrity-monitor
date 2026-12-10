"""Real official binary Word regression and fail-closed source guards."""
import base64
import zlib
import copy
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import collect_government_news as collector
import government_word_sources as word
from government_reviews import apply_confirmed_corrections

TITLE = "Full text: Statement on Joint Outcomes of the China-Australia Annual Leaders' Meeting"
IDENT = "33523e11f9723918c0c2"


class OfficialWordTests(unittest.TestCase):
    def setUp(self):
        fixtures = ROOT / "tests/fixtures"
        self.document = zlib.decompress(base64.b64decode((fixtures / "china-australia-2026-11-20.doc.zlib.base64").read_text()))
        self.text = (fixtures / "china-australia-2026-11-20.txt").read_text()

    @unittest.skipUnless(shutil.which("antiword"), "free legacy Word reader is installed in all CI/source jobs")
    def test_real_official_binary_retains_all_eleven_paragraphs_and_AI_agreement(self):
        self.assertEqual(hashlib.sha256(self.document).hexdigest(),
                         "96d9719cb34c089e68eef4fad463d1a13a1809ea2276af4e7962139f9b09fb73")
        result = collector.china_attachment_text(self.document, TITLE)
        self.assertEqual(result, self.text)
        for n in range(1, 12):
            self.assertIn(f"{n}. ", result)
        self.assertIn("AI safety, governance and application", result)
        self.assertIn("at a mutually convenient time.", result)
        self.assertNotIn("MERGEFORMAT", result)

    def reader(self, text=None, returncode=0):
        def run(args, **kwargs):
            self.assertEqual(args[1:], ["-m", "UTF-8.txt", "-w", "0", "-"])
            self.assertEqual(kwargs["input"], self.document)
            self.assertEqual(kwargs["timeout"], 10)
            self.assertNotIn("shell", kwargs)
            kwargs["stdout"].write(self.text.encode() if text is None else text)
            return subprocess.CompletedProcess(args, returncode)
        return run

    def test_missing_reader_timeout_and_invalid_documents_never_return_notice(self):
        with patch.object(word.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "requires the antiword"):
                collector.china_attachment_text(self.document, TITLE)
        for failure in (subprocess.TimeoutExpired("antiword", 10), OSError("reader unavailable")):
            with patch.object(word.shutil, "which", return_value="antiword"), patch.object(word.subprocess, "run", side_effect=failure):
                with self.assertRaises(RuntimeError):
                    collector.china_attachment_text(self.document, TITLE)
        for document in (b"not a Word file", word.OLE_WORD_MAGIC + b"x" * word.MAX_WORD_BYTES):
            with self.assertRaises(RuntimeError):
                word.extract_legacy_word(document, TITLE)

    def test_nonzero_empty_wrong_identity_bad_encoding_and_oversize_output_are_held(self):
        for raw, rc in ((None, 1), (b"", 0), (b"Different official document. " * 100, 0),
                        (b"\xff", 0), (b"x" * (word.MAX_WORD_BYTES + 1), 0)):
            with self.subTest(rc=rc, length=len(raw or b"")), patch.object(word.shutil, "which", return_value="antiword"), patch.object(word.subprocess, "run", side_effect=self.reader(raw, rc)):
                with self.assertRaises(RuntimeError):
                    collector.china_attachment_text(self.document, TITLE)

    def correction(self):
        return next(x for x in json.loads((ROOT / "data/government_corrections.json").read_text()) if x["id"] == IDENT)

    def original(self):
        return {"id": IDENT, "title": TITLE,
                "url": "https://english.www.gov.cn/news/202611/21/content_WS6b00f602c6d00ca5f9a0e8d0.html",
                "published_at": "2026-11-20T16:00:00+00:00", "published_date": "2026-11-21",
                "source_text_chars": 204, "translated_text_chars": 236,
                "classification_status": "provisional", "relevance": "not_related", "topics": [],
                "ai_announcement": {"status": "excluded", "reason": "no_ai_in_saved_monitor_record"}}

    def test_full_source_repair_is_literal_idempotent_and_does_not_call_a_model(self):
        fix = self.correction()
        self.assertEqual(fix["translation_evidence"]["english_translation"], self.text)
        self.assertTrue(collector.source_contains_quotes(self.text, fix))
        item = self.original()
        with patch.object(collector, "ask_openai") as provider:
            self.assertEqual(apply_confirmed_corrections([item], [fix]), ([IDENT], []))
        provider.assert_not_called()
        self.assertEqual(item["topics"], ["diplomacy_alliances", "artificial_intelligence", "climate_environment", "terrorism_organised_crime", "cyber"])
        self.assertEqual(item["ai_announcement"]["status"], "included")
        self.assertEqual(item["published_date"], "2026-11-21")
        self.assertFalse(item["human_reviewed"])
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [fix]), ([IDENT], []))
        self.assertEqual(item, before)
        self.assertLessEqual(len(item["english_summary"].split()), 45)
        self.assertLessEqual(len(item["ticker_message"].split()), 18)

    def test_source_revision_signed_and_failed_or_completed_AI_decisions_stay_protected(self):
        for change in ({"human_reviewed": True}, {"source_text_sha256": "later publisher revision"},
                       {"classification_status": "needs_review"}, {"topics": ["energy"]},
                       {"ai_announcement_attempt": {"status": "failed", "source": "retained seed"}},
                       {"ai_announcement_attempt": {"status": "started"}},
                       {"ai_announcement": {"status": "excluded", "reason": "no_explicit_ai_reference"}}):
            item = {**self.original(), **change}
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.correction()]), ([], [IDENT]))
            self.assertEqual(item, before)

    def test_word_reader_jobs_use_stable_ubuntu_package_image(self):
        # The 2026-12-10 ubuntu-latest image lacked Ubuntu apt package indexes.
        # These jobs install antiword, Poppler and OCR at runtime.
        readers = {
            "government-news.yml": ("collect",),
            "government-source-audit.yml": ("audit", "source_capture"),
            "workflow-validation.yml": ("regression",),
            "site.yml": ("publish",),
        }
        for filename, jobs in readers.items():
            workflow = (ROOT / ".github/workflows" / filename).read_text()
            for job in jobs:
                with self.subTest(workflow=filename, job=job):
                    block = re.search(rf"(?ms)^  {re.escape(job)}:\n(.*?)(?=^  [A-Za-z_][\w-]*:|\Z)", workflow).group(1)
                    self.assertIn("runs-on: ubuntu-24.04", block)
                    self.assertIn("uses: ./.github/actions/setup-word-reader", block)

    def test_all_runtime_jobs_install_reader_and_source_changes_wake_checkpoint(self):
        for filename in ("government-news.yml", "government-source-audit.yml", "workflow-validation.yml", "site.yml"):
            self.assertIn("uses: ./.github/actions/setup-word-reader", (ROOT / ".github/workflows" / filename).read_text())
        workflow = (ROOT / ".github/workflows/government-news.yml").read_text()
        self.assertIn("      - 'scripts/government_word_sources.py'", workflow)
        self.assertIn("      - '.github/actions/setup-word-reader/action.yml'", workflow)
