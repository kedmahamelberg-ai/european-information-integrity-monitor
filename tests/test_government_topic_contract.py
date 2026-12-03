"""Exercise all-topic evidence gates without making a model request."""
import copy
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect_government_news as collector
import audit_government_sources as audit
from government_topic_contract import (AI_TERMS, AI_COPY_GUIDANCE, TOPIC_GUIDANCE, has_explicit_ai_copy,
                                       validate_topic_checks)
from government_reviews import apply_confirmed_corrections


class TopicContractTests(unittest.TestCase):
    source = "The policy addresses AI misuse and water supply security."

    def labels(self):
        checks = dict.fromkeys(collector.TOPICS, "")
        checks.update(artificial_intelligence="AI misuse", water="water supply security")
        return dict(relevance="related", topics=["water", "artificial_intelligence"],
                    topic_checks=checks, evidence_status="claim_only", evidence_quote="AI misuse",
                    roles=[], viewpoint_structure="single_viewpoint", viewpoints=[], confidence=.9,
                    short_rationale="Water security and AI misuse policy.",
                    ticker_message="Policy addresses water security and AI misuse.")

    def test_expanded_terms_are_consistent_in_priority_and_published_copy(self):
        for term in ("GenAI", "generative artificial intelligence", "generative AI", "AGI",
                     "artificial general intelligence", "artificial superintelligence",
                     "super intelligence", "superintelligence"):
            with self.subTest(term=term):
                self.assertIsNotNone(AI_TERMS.search(term))
                self.assertTrue(collector.ai_topic_has_explicit_copy(
                    {"topics": ["artificial_intelligence"], "ticker_message": term + " safeguards"},
                    term + " safeguards"))

    def test_ambiguous_acronym_cannot_override_a_non_ai_meaning(self):
        self.assertFalse(has_explicit_ai_copy("Les ministres ont parlé; j'ai répondu"))
        for acronym in ("SAI", "ASI", "SI"):
            self.assertFalse(has_explicit_ai_copy(acronym))
            self.assertFalse(has_explicit_ai_copy(acronym, "AI policy. Supreme Audit Institution (SAI)."))
            self.assertTrue(has_explicit_ai_copy(acronym, "Artificial superintelligence (" + acronym + ") risks."))
        self.assertFalse(collector.ai_topic_has_explicit_copy(
            {"topics": ["artificial_intelligence"], "ticker_message": "SAI reforms"}, "SAI reforms"))

    def test_independent_secondary_topic_cannot_be_dropped(self):
        labels = self.labels()
        validate_topic_checks(labels, collector.TOPICS, self.source)
        labels["topics"] = ["water"]
        with self.assertRaisesRegex(ValueError, "disagree_with_topics"):
            validate_topic_checks(labels, collector.TOPICS, self.source)
        labels = self.labels(); labels["topic_checks"].pop("energy")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            validate_topic_checks(labels, collector.TOPICS, self.source)

    def test_source_evidence_must_be_literal_and_relevance_consistent(self):
        labels = self.labels(); labels["topic_checks"]["water"] = "invented water plan"
        with self.assertRaisesRegex(ValueError, "not_in_source"):
            validate_topic_checks(labels, collector.TOPICS, self.source)
        labels = self.labels(); labels["relevance"] = "not_related"
        with self.assertRaisesRegex(ValueError, "disagree_with_relevance"):
            validate_topic_checks(labels, collector.TOPICS, self.source)
        labels = self.labels(); labels.update(relevance="not_related", topics=[],
                                              topic_checks=dict.fromkeys(collector.TOPICS, ""))
        validate_topic_checks(labels, collector.TOPICS, "Routine cabinet appointments.")

    def test_selected_topic_cannot_be_explicitly_rejected_by_its_rationale(self):
        for code in collector.TOPICS:
            labels=self.labels()
            labels['topics']=[code]
            labels['topic_checks']=dict.fromkeys(collector.TOPICS,'')
            labels['topic_checks'][code]='AI misuse'
            labels['short_rationale']=code+' is not selected.'
            with self.subTest(topic=code),self.assertRaisesRegex(ValueError,'rationale_contradicts_topic'):
                validate_topic_checks(labels,collector.TOPICS,self.source)

    def test_rationale_contradiction_is_not_retried_with_identical_input(self):
        labels=self.labels();labels['short_rationale']='water is not selected.'
        with patch.dict(os.environ,OPENAI_API_KEY='test'),self.call_classifier(labels) as request:
            with self.assertRaisesRegex(collector.TopicCoverageError,'rationale_contradicts_topic'):
                collector.ask_openai(self.source)
        self.assertEqual(request.call_count,1)

    def call_classifier(self, labels):
        response = io.BytesIO(json.dumps({"status": "completed", "output_text": json.dumps(labels)}).encode())
        return patch.object(collector.urllib.request, "urlopen", return_value=response)

    def test_failed_coverage_is_held_without_an_identical_model_retry(self):
        labels = self.labels(); labels["topics"] = ["water"]
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(labels) as request:
            with self.assertRaises(collector.TopicCoverageError):
                collector.ask_openai(self.source)
        self.assertEqual(request.call_count, 1)

    def test_schema_requires_every_topic_but_evidence_checklist_stays_internal(self):
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(self.labels()) as request:
            result = collector.ask_openai(self.source)
        payload = json.loads(request.call_args.args[0].data)
        checks = payload["text"]["format"]["schema"]["properties"]["topic_checks"]
        self.assertEqual(set(checks["required"]), set(collector.TOPICS))
        self.assertNotIn("topic_checks", result)
        self.assertEqual(result["topic_contract_version"], "government-topics-1")
        self.assertIn(TOPIC_GUIDANCE, payload["input"][0]["content"])

    def test_auditor_gets_full_taxonomy_and_same_policy_position_rules(self):
        response = io.BytesIO(json.dumps({"status": "completed", "output_text": '{"issues":[]}'}).encode())
        with patch.dict(os.environ, OPENAI_API_KEY="test"), patch.object(audit.urllib.request, "urlopen", return_value=response) as request:
            audit.audit_model(self.source, {"url": "https://example.test/official"})
        system = json.loads(request.call_args.args[0].data)["input"][0]["content"]
        self.assertIn(TOPIC_GUIDANCE, system)
        for topic in collector.TOPICS:
            self.assertIn(topic, system)
        self.assertIn("passing agenda or sector list", system)
        self.assertIn("it need not already be implemented", system)

    def test_summary_and_ticker_writers_are_told_to_retain_substantive_ai_context(self):
        outputs = [(True, False, self.labels()),
                   (False, False, {"english_translation": self.source, "short_english_summary": self.source}),
                   (False, True, {"short_english_summary": self.source})]
        for classification, summary_only, output in outputs:
            with self.subTest(classification=classification, summary_only=summary_only):
                with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(output) as request:
                    collector.ask_openai(self.source, classification, summary_only=summary_only)
                task = json.loads(request.call_args.args[0].data)["input"][0]["content"]
                self.assertIn(AI_COPY_GUIDANCE, task)

    def test_focused_review_catches_missed_secondary_ai_and_repairs_held_copy(self):
        review = dict(evidence_quote="AI misuse", short_rationale="The policy addresses AI risk.",
                      short_english_summary=self.source, ticker_message="Policy addresses AI misuse.")
        for topics in (["water"], ["water", "artificial_intelligence"]):
            original = {"topics": topics, "ticker_message": "Water security policy."}
            with self.subTest(topics=topics), patch.object(collector, "ask_openai", return_value=review) as check:
                labels, summary = collector.review_ai_connection(self.source, original, "Water policy.")
                check.assert_called_once_with(self.source, False, ai_review=True)
                self.assertEqual(labels["topics"], ["water", "artificial_intelligence"])
                self.assertEqual(labels["ai_topic_evidence_quote"], "AI misuse")
                self.assertTrue(collector.ai_topic_has_explicit_copy(labels, summary))

    def test_incidental_ai_is_not_promoted_and_fabricated_evidence_is_rejected(self):
        original = {"topics": ["water"], "ticker_message": "Water security policy."}
        empty = dict.fromkeys(("evidence_quote", "short_rationale", "short_english_summary", "ticker_message"), "")
        with patch.object(collector, "ask_openai", return_value=empty):
            self.assertEqual(collector.review_ai_connection(self.source, original, "Water policy."),
                             (original, "Water policy."))
        with patch.object(collector, "ask_openai", return_value={**empty, "evidence_quote": "AI co-funding"}):
            with self.assertRaisesRegex(collector.ModelOutputError, "invalid_focused_ai_evidence_or_copy"):
                collector.review_ai_connection(self.source, original, "Water policy.")

    def test_china_policy_correction_is_bounded_and_preserves_signed_reviews(self):
        root = Path(__file__).resolve().parents[1]
        corrections = json.loads((root / "data/government_corrections.json").read_text())
        correction = next(x for x in corrections if x["id"] == "3900cc5869efd3f37747")
        self.assertIn("artificial_intelligence", correction["topics"])
        self.assertLessEqual(len(correction["english_summary"].split()), 45)
        self.assertLessEqual(len(correction["ticker_message"].split()), 18)
        signed = {"id": correction["id"], "human_reviewed": True, "topics": ["cyber"]}
        original = copy.deepcopy(signed)
        apply_confirmed_corrections([signed], [correction])
        self.assertEqual(signed, original)


if __name__ == "__main__":
    unittest.main()
