"""Exercise all-topic evidence gates without making a model request."""
import copy
import io
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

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

    def classification_answer(self):
        labels = self.labels()
        for field in ("relevance", "topics", "topic_checks"):
            del labels[field]
        decisions = self.topic_review_answer({"water": "p1", "artificial_intelligence": "p1"})
        return {**labels, "evidence_quote":"p1", "viewpoints": [{
                    "speaker": "Narrator", "summary": "The source describes the policy.",
                    "target": "The policy", "speaker_sentiment": "neutral", "evidence_quote": "p1"}],
                **{key: decisions[key] for key in ("source_sufficient", "topic_checks")}}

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

    def test_explicit_si_programme_link_is_not_an_unrelated_ai_mention(self):
        source = ("Trusted U.S. Super Intelligence technology through the United States’ SI Exports Program. "
                  "The contract delivers SI-enabled mission support.")
        self.assertTrue(has_explicit_ai_copy('SI-enabled mission support', source))
        self.assertFalse(has_explicit_ai_copy('SI-enabled mission support'))
        for unrelated in (
                'Super Intelligence was discussed. The SI Exports Program was also listed.',
                'The Supreme Audit Institution (SI) audits exports. Super Intelligence technology was discussed.',
                'Artificial intelligence helps audit the Supreme Audit Institution (SAI).'):
            with self.subTest(source=unrelated):
                self.assertFalse(has_explicit_ai_copy('SI-enabled mission support', unrelated))
        self.assertFalse(has_explicit_ai_copy('SAI', source))
        self.assertFalse(has_explicit_ai_copy('ASI', source))

    def test_secondary_si_defence_evidence_survives_complete_source_confirmation(self):
        expansion = ('The United States and the Philippines agreed to partner on supply the Philippines’ '
                     'sovereign cloud infrastructure with trusted U.S. Super Intelligence technology '
                     'through the United States’ SI Exports Program.')
        late = ('The contract delivers SI-enabled mission support, expands U.S.-Philippine defense '
                'cooperation, and improves interoperability.')
        source = expansion + ' ' + 'The release also lists ordinary commercial deals. ' * 150 + late
        passages = collector.topic_source_passages(source)
        anchor = next(key for key, text in passages.items() if text == late)
        review = self.topic_review_answer({'military_defence': anchor, 'artificial_intelligence': anchor})
        review.update(short_rationale='The contract uses Super Intelligence for defence mission support.',
                      ticker_message='Philippine defence contract uses Super Intelligence for mission support.')
        confirmation = self.topic_confirmation(review, ['military_defence', 'artificial_intelligence'])
        labels = self.labels()
        labels.update(topics=['military_defence'], short_rationale='A defence cooperation contract.',
                      ticker_message='Philippines expands defence cooperation.')
        with patch.dict(os.environ, OPENAI_API_KEY='test'), self.call_classifier(review, confirmation) as request:
            result = collector.review_topic_coverage(source, labels)
        self.assertEqual(result['topics'], ['military_defence', 'artificial_intelligence'])
        self.assertEqual(result['ai_topic_evidence_quote'], late)
        self.assertEqual(request.call_count, 2)
        submitted = json.loads(request.call_args_list[-1].args[0].data)
        self.assertEqual(json.loads(submitted['input'][1]['content'])['full_official_source'], source)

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
        labels=self.classification_answer();labels['short_rationale']='water is not selected.'
        with patch.dict(os.environ,OPENAI_API_KEY='test'),self.call_classifier(labels) as request:
            with self.assertRaisesRegex(collector.TopicCoverageError,'rationale_contradicts_topic'):
                collector.ask_openai(self.source)
        self.assertEqual(request.call_count,1)

    def test_late_fish_stock_protection_survives_extraction_and_full_source_review(self):
        # A long sector release must not hide a later independently qualifying topic.
        food = "Our goal is agricultural self-sufficiency."
        late = "Conservation measures respond to Adriatic fish stocks depleted by overfishing."
        filler = "The minister discussed routine sector production and funding. " * 130
        page = ('<div class="article-intro">' + food + '</div>'
                '<div class="article-content"><p>' + filler + '</p><p>' + late + '</p></div>')
        item = dict(country_code="HR", url="https://vlada.gov.hr/example/47706")
        with patch.object(collector, "fetch", return_value=(item["url"], page.encode())):
            source = collector.article_text(item)
        self.assertGreater(source.index(late), 6000)
        self.assertTrue(source.endswith(late))
        passages = collector.topic_source_passages(source)
        anchor = next(key for key, text in passages.items() if text == late)
        decisions = self.topic_review_answer({"food_security": "p1", "climate_environment": anchor})
        classification = self.classification_answer()
        classification.update({key: decisions[key] for key in ("source_sufficient", "topic_checks")},
                              short_rationale="Food self-sufficiency and protection of depleted wild fish stocks.")
        review = dict(decisions, short_rationale=classification["short_rationale"],
                      ticker_message="Croatia supports food self-sufficiency and protection of depleted Adriatic fish stocks.")
        confirmation = self.topic_confirmation(review, ["food_security", "climate_environment"])
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(
                classification, review, confirmation) as request:
            classified = collector.ask_openai(source)
            result = collector.review_topic_coverage(source, {"topics": ["food_security"]})
        self.assertEqual(classified["topics"], ["food_security", "climate_environment"])
        self.assertEqual(result["topics"], classified["topics"])
        for call in request.call_args_list[:2]:
            payload = json.loads(call.args[0].data)
            supplied = json.loads(payload["input"][1]["content"])["source_passages"]
            self.assertEqual(" ".join(supplied.values()), source)
            self.assertEqual(supplied[anchor], late)
        payload = json.loads(request.call_args_list[-1].args[0].data)
        self.assertEqual(json.loads(payload["input"][1]["content"])["full_official_source"], source)

    def test_natural_environment_topic_rejection_is_held_without_a_model_replay(self):
        labels = self.classification_answer()
        for decision in labels["topic_checks"]:
            decision["passage_id"] = "p1" if decision["topic"] == "climate_environment" else ""
        labels["short_rationale"] = "Climate and environment is not supported."
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(labels) as request:
            with self.assertRaisesRegex(collector.TopicCoverageError, "rationale_contradicts_topic"):
                collector.ask_openai("Conservation measures protect fish stocks from overfishing.")
        self.assertEqual(request.call_count, 1)

    def test_source_confirmed_fish_correction_is_bounded_and_preserves_signed_reviews(self):
        corrections = json.loads((Path(__file__).resolve().parents[1] /
                                 "data/government_corrections.json").read_text())
        correction = next(c for c in corrections if c["id"] == "1ae6945a573a31bc47e8")
        item = dict(id=correction["id"], human_reviewed=True, topics=["food_security"])
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [correction]), ([], [item["id"]]))
        self.assertEqual(item, before)
        item = dict(id=correction["id"], source_text_sha256="changed-source", topics=["food_security"])
        self.assertEqual(apply_confirmed_corrections([item], [correction]), ([], [item["id"]]))
        item = dict(id=correction["id"], source_text_sha256=correction["reviewed_source_sha256"],
                    url=correction["source_url"], title="Saved title", published_at="saved-date",
                    source_text_chars=9439, translated_text_chars=9881, topics=["food_security"])
        # The exact source evidence binding must also match before a correction is applied.
        from government_reviews import source_evidence_fingerprint
        bound = dict(correction, source_evidence_fingerprint=source_evidence_fingerprint(item))
        self.assertEqual(apply_confirmed_corrections([item], [bound]), ([item["id"]], []))
        self.assertEqual(item["topics"], ["food_security", "climate_environment"])
        self.assertEqual(item["published_at"], "saved-date")
        self.assertEqual(item["classification_status"], "provisional")
        self.assertFalse(item["human_reviewed"])
        self.assertNotIn("artificial_intelligence", item["topics"])

    def test_classifier_quotation_prose_is_replaced_by_exact_source_passages(self):
        labels=self.classification_answer()
        labels["roles"]=[dict(entity="Government",entity_code="CHE",role="readiness",
                              evidence_quote="p1",rationale="The policy prepares for AI misuse.")]
        labels["viewpoints"]=[dict(speaker="Government",summary="The policy addresses AI misuse.",
            target="AI systems",speaker_sentiment="neutral",evidence_quote="p1")]
        with patch.dict(os.environ,OPENAI_API_KEY="test"),self.call_classifier(labels) as request:
            result=collector.ask_openai(self.source)
        properties=json.loads(request.call_args.args[0].data)["text"]["format"]["schema"]["properties"]
        for schema in [properties["evidence_quote"],properties["roles"]["items"]["properties"]["evidence_quote"],
                       properties["viewpoints"]["items"]["properties"]["evidence_quote"]]:
            self.assertEqual(schema["enum"],["","p1"])
        self.assertEqual(result["evidence_quote"],self.source)
        self.assertEqual(result["roles"][0]["evidence_quote"],self.source)
        self.assertEqual(result["viewpoints"][0]["evidence_quote"],self.source)

    def test_unknown_quote_anchor_is_held_without_an_identical_retry(self):
        for anchor in ("p999", "A paraphrase invented by the model."):
            labels=self.classification_answer();labels["evidence_quote"]=anchor
            with self.subTest(anchor=anchor),patch.dict(os.environ,OPENAI_API_KEY="test"),self.call_classifier(labels) as request:
                with self.assertRaisesRegex(collector.ModelOutputError,"classification_quote_invalid_passage_id"):
                    collector.ask_openai(self.source)
            self.assertEqual(request.call_count,1)

    def test_quote_schema_stays_within_provider_enum_budget_for_long_sources(self):
        def enum_count(value):
            if isinstance(value,dict):
                return len(value.get("enum",[]))+sum(enum_count(v) for k,v in value.items() if k!="enum")
            return sum(enum_count(v) for v in value) if isinstance(value,list) else 0
        for count in (200,201,400):
            source=" ".join(f"Complete source sentence {i}." for i in range(count))
            with self.subTest(count=count),patch.dict(os.environ,OPENAI_API_KEY="test"),self.call_classifier(self.classification_answer()) as request:
                collector.ask_openai(source)
            payload=json.loads(request.call_args.args[0].data)
            self.assertLessEqual(enum_count(payload["text"]["format"]["schema"]),1000)
            supplied=json.loads(payload["input"][1]["content"])["source_passages"]
            self.assertEqual(" ".join(supplied.values()),source)

    def test_dsrb_source_correction_retains_existing_topics_roles_and_native_day(self):
        corrections=json.loads((Path(__file__).resolve().parents[1]/"data/government_corrections.json").read_text())
        correction=next(c for c in corrections if c["id"]=="2165a16aefd454d06a62")
        item=dict(id=correction["id"],url=correction["source_url"],
            title="Minister Champagne signs the Articles of Agreement to establish the DSRB and strengthens economic ties with Europe",
            published_at="2026-11-30T05:00:00+00:00",published_date="2026-11-30",
            source_text_chars=5688,translated_text_chars=5688,
            source_text_sha256=correction["reviewed_source_sha256"],
            relevance="related",topics=["military_defence","diplomacy_alliances","economic_financial_security"],
            roles=[dict(entity="Canada",entity_code="CAN",role="readiness")])
        roles=copy.deepcopy(item["roles"])
        changed_source=dict(item,source_text_sha256="changed-original")
        self.assertEqual(apply_confirmed_corrections([changed_source],[correction]),([],[item["id"]]))
        signed=dict(item,human_reviewed=True);before=copy.deepcopy(signed)
        self.assertEqual(apply_confirmed_corrections([signed],[correction]),([],[item["id"]]))
        self.assertEqual(signed,before)
        self.assertEqual(apply_confirmed_corrections([item],[correction]),([item["id"]],[]))
        self.assertEqual(item["topics"],["military_defence","diplomacy_alliances","economic_financial_security","technology_supply_chains"])
        self.assertEqual(item["roles"],roles)
        self.assertEqual(item["published_date"],"2026-11-30")
        self.assertFalse(item["human_reviewed"])
        self.assertEqual(item["classification_status"],"provisional")
        self.assertNotIn("artificial_intelligence",item["topics"])

    def test_public_supply_chain_topic_name_cannot_be_denied_while_selected(self):
        from government_topic_contract import topic_rationale_conflicts
        self.assertTrue(topic_rationale_conflicts(
            "Technology and supply chains is not supported.",["technology_supply_chains"]))
        self.assertFalse(topic_rationale_conflicts(
            "Technology and supply chains is supported; civil_protection is not selected.",
            ["technology_supply_chains"]))

    def call_classifier(self, *answers):
        responses = [io.BytesIO(json.dumps({"status": "completed", "output_text": json.dumps(answer)}).encode())
                     for answer in answers]
        return patch.object(collector.urllib.request, "urlopen", side_effect=responses)

    def test_failed_coverage_is_held_without_an_identical_model_retry(self):
        labels = self.classification_answer()
        labels["topic_checks"][1]["topic"] = "water"
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(labels) as request:
            with self.assertRaisesRegex(collector.TopicCoverageError, "invalid_topic"):
                collector.ask_openai(self.source)
        self.assertEqual(request.call_count, 1)

    def test_schema_requires_every_topic_but_evidence_checklist_stays_internal(self):
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(self.classification_answer()) as request:
            result = collector.ask_openai(self.source)
        payload = json.loads(request.call_args.args[0].data)
        properties = payload["text"]["format"]["schema"]["properties"]
        checks = properties["topic_checks"]
        self.assertNotIn("topics", properties)
        self.assertNotIn("relevance", properties)
        self.assertEqual(checks["minItems"], len(collector.TOPICS))
        self.assertEqual(checks["maxItems"], len(collector.TOPICS))
        self.assertEqual(checks["items"]["properties"]["topic"]["enum"], collector.TOPICS)
        self.assertEqual(checks["items"]["properties"]["passage_id"]["enum"], ["", "p1"])
        self.assertNotIn("topic_checks", result)
        self.assertEqual(result["topic_contract_version"], collector.TOPIC_CONTRACT_VERSION)
        self.assertEqual(result["topics"], ["water", "artificial_intelligence"])
        self.assertEqual(result["relevance"], "related")
        self.assertIn(TOPIC_GUIDANCE, payload["input"][0]["content"])

    def topic_review_answer(self, evidence):
        checks = {**evidence, **{code: "" for code in collector.TOPICS if code not in evidence}}
        return {
            "source_sufficient": True,
            "topic_checks": [{"topic": code, "passage_id": anchor} for code, anchor in checks.items()],
            "evidence_status": "reported" if evidence else "unclear",
            "short_rationale": "The release describes concrete safeguards." if evidence else "",
            "ticker_message": "Government describes new security measures." if evidence else "",
        }

    def topic_confirmation(self, review, confirmed):
        return {"confirmed_topics": confirmed, "short_rationale": review["short_rationale"],
                "ticker_message": review["ticker_message"]}

    def test_blind_review_checks_the_same_full_source_and_adds_secondary_labels(self):
        source = ("The energy authority will build strategic gas reserves. "
                  "It will restore drinking-water service after flooding. "
                  "The plan mandates cybersecurity controls for essential utilities.")
        evidence = {
            "water": "It will restore drinking-water service after flooding.",
            "cyber": "The plan mandates cybersecurity controls for essential utilities.",
        }
        original = {"topics": ["energy"], "relevance": "related", "roles": [{"entity": "EU"}],
                    "ticker_message": "Government plans strategic gas reserves."}
        review = self.topic_review_answer({"water": "p2", "cyber": "p3"})
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(
                review, {**self.topic_confirmation(review, ["energy", *evidence]),
                         "ticker_message": "Government orders gas reserves, water restoration and cybersecurity controls."}) as request:
            result = collector.review_topic_coverage(source, original)
        payload = json.loads(request.call_args_list[0].args[0].data)
        passages = json.loads(payload["input"][1]["content"])["source_passages"]
        self.assertEqual(" ".join(passages.values()), source)
        self.assertEqual(passages["p2"], evidence["water"])
        self.assertEqual(passages["p3"], evidence["cyber"])
        task = payload["input"][0]["content"]
        self.assertIn(TOPIC_GUIDANCE, task)
        self.assertNotIn(original["ticker_message"], task)
        checks = payload["text"]["format"]["schema"]["properties"]["topic_checks"]
        self.assertEqual(checks["items"]["properties"]["topic"]["enum"], collector.TOPICS)
        self.assertEqual(checks["items"]["properties"]["passage_id"]["enum"], ["", "p1", "p2", "p3"])
        self.assertEqual(original["topics"], ["energy"])
        self.assertEqual(result["topics"], ["energy", "water", "cyber"])
        self.assertEqual(result["roles"], original["roles"])
        self.assertEqual(result["ticker_message"], "Government orders gas reserves, water restoration and cybersecurity controls.")
        self.assertEqual(result["recovered_topic_evidence"], evidence)

    def test_confirmation_rejects_a_verbatim_but_incidental_connection(self):
        ai = "The council advises on implementing the national AI strategy."
        sector = "The strategy promotes innovation in the creative sector."
        source = f"{ai} {sector}"
        review = self.topic_review_answer({"artificial_intelligence": "p1", "technology_supply_chains": "p2"})
        confirmation = {"confirmed_topics": ["artificial_intelligence"],
                        "short_rationale": "The council advises on national AI policy.",
                        "ticker_message": ai}
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(
                review, confirmation) as request:
            result = collector.review_topic_coverage(source, {"topics": []})
        payload = json.loads(request.call_args.args[0].data)
        self.assertEqual(json.loads(payload["input"][1]["content"]),
                         {"full_official_source": source, "proposed_evidence": {
                             "artificial_intelligence": ai, "technology_supply_chains": sector}})
        self.assertEqual(result["topics"], ["artificial_intelligence"])
        self.assertEqual(result["recovered_topic_evidence"], {"artificial_intelligence": ai})

    def test_blind_review_can_recover_a_source_initially_classed_unrelated(self):
        source = "The ministry ordered a strategic grain reserve to withstand import disruptions."
        original = {"topics": [], "relevance": "not_related", "evidence_status": "unclear",
                    "short_rationale": "Routine announcement.", "ticker_message": "Ministry announces plan."}
        answer = self.topic_review_answer({"food_security": "p1"})
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(
                answer, self.topic_confirmation(answer, ["food_security"])):
            result = collector.review_topic_coverage(source, original)
        self.assertEqual(result["topics"], ["food_security"])
        self.assertEqual(result["relevance"], "related")
        self.assertEqual(result["evidence_status"], "reported")
        self.assertEqual(result["evidence_quote"], source)
        self.assertEqual(result["ticker_message"], answer["ticker_message"])

    def test_blind_review_can_replace_unusable_first_pass_ticker(self):
        source = "The ministry ordered a strategic grain reserve."
        original = {"topics": ["economic_financial_security"], "ticker_message": "word " * 46}
        answer = self.topic_review_answer({"food_security": "p1"})
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(
                answer, self.topic_confirmation(answer, ["food_security"])):
            result = collector.review_topic_coverage(source, original)
        self.assertEqual(result["topics"], ["food_security"])
        self.assertEqual(result["ticker_message"], answer["ticker_message"])

    def test_blind_review_can_leave_incidental_mentions_unlabelled(self):
        source = "The conference agenda includes energy, AI and maritime trade."
        original = {"topics": [], "relevance": "not_related"}
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(
                self.topic_review_answer({})):
            result = collector.review_topic_coverage(source, original)
        self.assertEqual(result["topics"], [])
        self.assertEqual(result["relevance"], "not_related")
        self.assertNotIn("recovered_topic_evidence", result)

    def test_blind_review_rejects_missing_checks_and_unknown_passage_ids(self):
        fabricated = self.topic_review_answer({"water": "p9999"})
        incomplete = self.topic_review_answer({})
        incomplete["topic_checks"].pop()
        for answer, error in ((fabricated, "invalid_passage"), (incomplete, "checks_incomplete")):
            with self.subTest(error=error), patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(
                    answer, answer) as request:
                with self.assertRaisesRegex(collector.TopicCoverageError, error):
                    collector.review_topic_coverage(self.source, {"topics": []})
                self.assertEqual(request.call_count, 2)
                first, second = [json.loads(c.args[0].data) for c in request.call_args_list]
                self.assertEqual(first["input"][1], second["input"][1])
                self.assertNotIn(error, first["input"][0]["content"])
                self.assertIn(error, second["input"][0]["content"])

    def test_blind_review_recovers_after_a_bad_passage_reference(self):
        source = "The ministry ordered a strategic grain reserve."
        invalid = self.topic_review_answer({"food_security": "p9999"})
        corrected = self.topic_review_answer({"food_security": "p1"})
        with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(
                invalid, corrected, self.topic_confirmation(corrected, ["food_security"])):
            result = collector.review_topic_coverage(source, {"topics": []})
        self.assertEqual(result["recovered_topic_evidence"], {"food_security": source})

    def test_numbered_passages_preserve_the_entire_source(self):
        source = "A headline\n\n" + "A long official passage " * 40 + "ends here.\nThe final statement."
        passages = collector.topic_source_passages(source)
        self.assertEqual(" ".join(passages.values()), " ".join(source.split()))
        self.assertEqual(next(reversed(passages.values())), "The final statement.")
        self.assertTrue(all(len(passage) <= 400 for passage in passages.values()))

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
        outputs = [(True, False, self.classification_answer()),
                   (False, False, {"english_translation": self.source, "short_english_summary": self.source}),
                   (False, True, {"short_english_summary": self.source})]
        for classification, summary_only, output in outputs:
            with self.subTest(classification=classification, summary_only=summary_only):
                with patch.dict(os.environ, OPENAI_API_KEY="test"), self.call_classifier(output) as request:
                    collector.ask_openai(self.source, classification, summary_only=summary_only)
                task = json.loads(request.call_args.args[0].data)["input"][0]["content"]
                self.assertIn(AI_COPY_GUIDANCE, task)

    def test_prompt_size_fallback_preserves_full_cabinet_release(self):
        source = "Routine government material. " * 920 + self.source
        examples = [{"title": f"Official release #{i}", "topics": ["water"],
                     "short_rationale": "An extended calibration reason " * 30} for i in range(30)]
        rejection = HTTPError("https://api.openai.com/v1/responses", 400, "Bad Request", {},
                              io.BytesIO(b'{"error":{"code":"invalid_prompt","message":"Request too large"}}'))
        labels = self.classification_answer()
        labels["topic_checks"][0]["passage_id"] = "p921"
        labels["topic_checks"][1]["passage_id"] = "p921"
        response = io.BytesIO(json.dumps({"status": "completed", "output_text": json.dumps(labels)}).encode())
        with patch.dict(os.environ, OPENAI_API_KEY="test"), patch.object(
                collector.urllib.request, "urlopen", side_effect=[rejection, response]) as request:
            result = collector.ask_openai(source, examples=examples)
        self.assertEqual(result["topics"], ["water", "artificial_intelligence"])
        first, second = [json.loads(c.args[0].data) for c in request.call_args_list]
        self.assertEqual(first["input"][1], second["input"][1])
        self.assertEqual(" ".join(json.loads(first["input"][1]["content"])["source_passages"].values()), source)
        self.assertIn("Examples of reviewed topic decisions", first["input"][0]["content"])
        self.assertNotIn("Examples of reviewed topic decisions", second["input"][0]["content"])
        self.assertLessEqual(len(first["input"][0]["content"].encode()) -
                             len(second["input"][0]["content"].encode()), 3650)

    def test_policy_rejection_is_not_retried_with_fewer_examples(self):
        rejection = HTTPError("https://api.openai.com/v1/responses", 400, "Bad Request", {},
                              io.BytesIO(b'{"error":{"code":"invalid_prompt","message":"Flagged by safety policy"}}'))
        examples = [{"title": "Official release", "topics": ["water"], "short_rationale": "Drought response."}]
        with patch.dict(os.environ, OPENAI_API_KEY="test"), patch.object(
                collector.urllib.request, "urlopen", side_effect=rejection) as request:
            with self.assertRaises(collector.ModelRequestError) as raised:
                collector.ask_openai(self.source, examples=examples)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(raised.exception.stage, "classification")
        self.assertEqual(raised.exception.diagnostics["provider_code"],"invalid_prompt")
        self.assertTrue(raised.exception.diagnostics["policy_denial"])
        self.assertIn("source_sha256",raised.exception.diagnostics)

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

class ExplicitRejectionTests(unittest.TestCase):
    def test_denial_applies_to_every_topic_but_allows_exceptions(self):
        from government_topic_contract import topic_rationale_conflicts as conflicts
        for text in ('Correction: no topic qualifies, since the measure is general.',
                     'General goals, so no security topic qualifies.',
                     'Dialogue, so no topic qualifies as a security narrative.'):
            self.assertTrue(conflicts(text, ['climate_environment']))
            self.assertFalse(conflicts(text, []))
        for text in ('No other topic qualifies.', 'No topic qualifies except cyber.'):
            self.assertFalse(conflicts(text, ['cyber']))
