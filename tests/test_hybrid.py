import copy
import json
import unittest
from unittest.mock import patch
from eiim.hybrid import (
    classify_comment_batch,
    validate_label,
    retained_inputs,
    reclassify,
    schema,
)
from eiim.services import ClassificationUnavailable
from eiim.storage import MemoryStore, record
from eiim.core import config


def document():
    return {
        "sections": [
            {
                "id": "transcript:0",
                "text": "We must prepare our defence. This attack is awful.",
            }
        ],
        "comments": [{"comment_id": "c", "text_english": "This attack is awful."}],
        "transcript_truncated": False,
    }


def label():
    return {
        "relevance": "related",
        "topics": ["military_defence"],
        "evidence_status": "reported",
        "evidence": {
            "quote": "We must prepare our defence.",
            "source_id": "transcript:0",
        },
        "rationale": "Defensive preparation is discussed.",
        "roles": [
            {
                "entity": "France",
                "entity_code": "FR",
                "role": "readiness",
                "evidence": {
                    "quote": "We must prepare our defence.",
                    "source_id": "transcript:0",
                },
                "rationale": "Example identified speaker.",
            }
        ],
        "viewpoint_structure": "single_viewpoint",
        "viewpoints": [
            {
                "viewpoint_id": "viewpoint_1",
                "speaker": "Narrator",
                "target": "Attack",
                "speaker_sentiment": "negative",
                "summary": "The narrator calls for defence preparation and condemns an attack.",
                "evidence": {
                    "quote": "This attack is awful.",
                    "source_id": "transcript:0",
                },
            }
        ],
        "content_reference": {
            "speaker": "Narrator",
            "target": "Attack",
            "speaker_sentiment": "negative",
            "summary": "The narrator calls for defence preparation and condemns an attack.",
            "evidence": {"quote": "This attack is awful.", "source_id": "transcript:0"},
        },
        "confidence": 0.8,
        "comments": [
            {
                "comment_id": "c",
                "viewpoint_ids": ["viewpoint_1"],
                "alignment": "supports",
                "response_focus": "main_message",
                "stance_target": "The narrator’s condemnation of the attack",
                "sentiment": "negative",
                "sentiment_target": "attack",
                "rationale": "Condemns the same attack.",
            }
        ],
        "execution": [
            {
                "category": c,
                "status": "not_observable",
                "evidence": {"quote": "", "source_id": ""},
                "rationale": "Insufficient modality.",
            }
            for c in config("hybrid")["execution"]
        ],
    }


class HybridTests(unittest.TestCase):
    def test_comment_batches_share_schema_and_restore_original_ids(self):
        class Fake:
            def __init__(self):
                self.shapes = []
            def request(self, text, prompt, shape, kind):
                doc = json.loads(text)
                self.shapes.append(shape)
                items = []
                for comment in doc["comments"]:
                    item = copy.deepcopy(label()["comments"][0])
                    item["comment_id"] = comment["comment_id"]
                    items.append(item)
                return {"parsed": {"comments": items}, "model_version": "test"}
        fake = Fake()
        base = {"viewpoints": label()["viewpoints"], "sections": document()["sections"]}
        for ids in (["a", "b"], ["x", "y"]):
            source = dict(base, comments=[{"comment_id": i, "text_english": "Agreed"} for i in ids])
            output, _ = classify_comment_batch(fake, source, "prompt")
            self.assertEqual([c["comment_id"] for c in output], ids)
        self.assertEqual(fake.shapes[0], fake.shapes[1])

    def test_comment_batch_shape_failure_falls_back_to_single_comments(self):
        class Fake:
            def __init__(self):
                self.sizes = []

            def request(self, text, prompt, shape, kind):
                doc = json.loads(text)
                self.sizes.append(len(doc["comments"]))
                if len(doc["comments"]) > 1:
                    raise ClassificationUnavailable("duplicate comment IDs")
                item = copy.deepcopy(label()["comments"][0])
                item["comment_id"] = doc["comments"][0]["comment_id"]
                return {"parsed": {"comments": [item]}, "model_version": "test"}

        comment_input = {
            "viewpoint_structure": label()["viewpoint_structure"],
            "viewpoints": label()["viewpoints"],
            "content_reference": label()["content_reference"],
            "comments": [
                {"comment_id": "c1", "text_english": "Agreed"},
                {"comment_id": "c2", "text_english": "Agreed"},
            ],
        }
        fake = Fake()
        comments, models = classify_comment_batch(fake, comment_input, "prompt")
        self.assertEqual(fake.sizes, [2, 1, 1])
        self.assertEqual([c["comment_id"] for c in comments], ["c1", "c2"])
        self.assertEqual(models, ["test", "test"])

    def test_negative_sentiment_can_support(self):
        self.assertEqual(
            validate_label(label(), document())["comments"][0]["alignment"], "supports"
        )

    def test_debate_preserves_each_viewpoint_and_routes_comment_alignment(self):
        x, doc = label(), document()
        doc["sections"][0]["text"] += " Others argue Ceuta should not be part of Spain."
        x["viewpoint_structure"] = "multiple_viewpoints"
        x["viewpoints"].append(
            {
                "viewpoint_id": "viewpoint_2",
                "speaker": "Debate participant B",
                "summary": "Ceuta should not be part of Spain.",
                "target": "Ceuta's sovereignty",
                "speaker_sentiment": "negative",
                "evidence": {
                    "quote": "Ceuta should not be part of Spain",
                    "source_id": "transcript:0",
                },
            }
        )
        x["comments"][0].update(
            viewpoint_ids=["viewpoint_2"],
            stance_target="Ceuta should not be part of Spain",
        )
        out = validate_label(x, doc)
        self.assertEqual(out["comments"][0]["viewpoint_ids"], ["viewpoint_2"])

    def test_substantive_comment_cannot_reference_unknown_or_no_viewpoint(self):
        for viewpoint_ids in [[], ["invented_side"]]:
            x = label()
            x["comments"][0]["viewpoint_ids"] = viewpoint_ids
            with self.assertRaises(ValueError):
                validate_label(x, document())

    def test_single_viewpoint_structure_requires_exactly_one_viewpoint(self):
        x = label()
        x["viewpoints"].append(copy.deepcopy(x["viewpoints"][0]))
        x["viewpoints"][1]["viewpoint_id"] = "viewpoint_2"
        with self.assertRaisesRegex(ValueError, "single_viewpoint"):
            validate_label(x, document())

    def test_citation_repair_supplies_source_without_accepting_paraphrase(self):
        from eiim.hybrid import repair_evidence_options

        x = label()
        x["evidence"]["quote"] = "We should prepare our defence."
        options = repair_evidence_options(document(), x)
        self.assertEqual(options[0]["text"], document()["sections"][0]["text"])
        self.assertEqual(options[0]["source_id"], "transcript:0")
        with self.assertRaises(ValueError):
            validate_label(x, document())

    def test_related_video_allows_inapplicable_execution_category(self):
        x = label()
        x["evidence"]["quote"] = "Invented quotation"
        x["execution"][0]["status"] = "not_applicable"
        with self.assertRaises(ValueError) as error:
            validate_label(x, document())
        self.assertIn("evidence: quotation not found", str(error.exception))
        self.assertNotIn("not_applicable is forbidden", str(error.exception))

    def test_role_requires_exact_evidence(self):
        x = label()
        x["roles"][0]["evidence"]["quote"] = "invented"
        with self.assertRaises(ValueError):
            validate_label(x, document())

    def test_active_execution_omits_imagery(self):
        self.assertEqual(len(config("hybrid")["execution"]), 4)
        self.assertNotIn("imagery_visual", config("hybrid")["execution"])

    def test_resource_topic_does_not_require_military_role(self):
        x, doc = label(), document()
        doc["sections"].append(
            {
                "id": "transcript:1",
                "text": "Our groundwater is unsafe and its quantity is not infinite.",
            }
        )
        x.update(
            topics=["water"],
            roles=[],
            evidence={
                "source_id": "transcript:1",
                "quote": "Our groundwater is unsafe",
            },
        )
        validate_label(x, doc)
        self.assertNotIn("context", schema()["properties"])
        self.assertNotIn("domains", schema()["properties"])

    def test_neutral_video_allows_comment_stance(self):
        from eiim.hybrid import validate_comments
        from eiim.hybrid_review import video_values

        x, doc = label(), document()
        doc["sections"][0]["text"] = "The deployment began today."
        x.update(topics=[], roles=[], relevance="not_related")
        x["evidence"] = {"quote": "", "source_id": ""}
        x["content_reference"] = {
            "speaker": "Reporter",
            "target": "Deployment",
            "speaker_sentiment": "neutral",
            "summary": "A deployment began today.",
            "evidence": {
                "quote": "The deployment began today.",
                "source_id": "transcript:0",
            },
        }
        x["viewpoints"] = [
            {
                "viewpoint_id": "viewpoint_1",
                "speaker": "Reporter",
                "target": "Deployment",
                "speaker_sentiment": "neutral",
                "summary": "A deployment began today.",
                "evidence": {
                    "quote": "The deployment began today.",
                    "source_id": "transcript:0",
                },
            }
        ]
        for e in x["execution"]:
            e["status"] = "not_applicable"
        x["comments"][0].update(
            alignment="opposes",
            stance_target="The deployment",
            rationale="Rejects the deployment as reckless.",
        )
        doc["comments"][0]["text_english"] = "That deployment is reckless."
        validate_label(x, doc)
        validate_comments(
            {"comments": x["comments"]},
            dict(
                doc,
                content_reference=x["content_reference"],
                viewpoints=x["viewpoints"],
            ),
        )
        self.assertNotIn("stance", schema()["properties"])
        self.assertNotIn("stance", video_values(x))

    def test_stance_requires_target_and_rejects_retired_gate(self):
        x = label()
        x["comments"][0]["stance_target"] = ""
        with self.assertRaises(ValueError):
            validate_label(x, document())
        x["comments"][0]["alignment"] = "no_video_stance"
        with self.assertRaises(ValueError):
            validate_label(x, document())
        x["comments"][0]["alignment"] = "unclear"
        validate_label(x, document())

    def test_every_comment_exactly_once(self):
        for comments in [
            [],
            label()["comments"] * 2,
            [{**label()["comments"][0], "comment_id": "other"}],
        ]:
            x = label()
            x["comments"] = comments
            with self.assertRaises(ValueError):
                validate_label(x, document())

    def test_unrelated_clears_topics_roles_and_keeps_execution(self):
        x = label()
        x.update(relevance="not_related")
        x["execution"][0].update(
            status="present",
            evidence={
                "quote": "We must prepare our defence.",
                "source_id": "transcript:0",
            },
        )
        normalized = validate_label(x, document())
        self.assertEqual(normalized["topics"], [])
        self.assertEqual(normalized["roles"], [])
        self.assertEqual(normalized["execution"][0]["status"], "present")
        self.assertEqual(
            normalized["execution"][0]["evidence"]["quote"],
            "We must prepare our defence.",
        )

    def test_unrelated_still_requires_grounded_content_reference(self):
        x = label()
        x.update(relevance="not_related")
        x["content_reference"]["evidence"] = {"quote": "", "source_id": ""}
        with self.assertRaises(ValueError) as error:
            validate_label(x, document())
        self.assertIn("content_reference.evidence", str(error.exception))

    def make_transcript_store(self):
        s = MemoryStore()
        batch = "2026-W40"
        s.write(
            batch,
            [
                record(
                    "candidate_videos",
                    batch,
                    "v",
                    {
                        "video_id": "v",
                        "title": "We must prepare our defence.",
                        "original_audio_language": "en",
                    },
                    "v",
                ),
                record(
                    "sampled_videos", batch, "v", {"selected_for_sample": True}, "v"
                ),
            ],
        )
        self.assertFalse(retained_inputs(s, batch)[0])
        s.write(
            batch,
            [
                record(
                    "pipeline_runs",
                    batch,
                    "access",
                    {
                        "english_access_video_id": "v",
                        "policy_version": "english-access-1.0",
                        "eligible": True,
                        "original_language": "en",
                        "transcript_english": [
                            {
                                "text": "We must prepare our defence. This attack is awful.",
                                "start": 0,
                            }
                        ],
                    },
                    "v",
                )
            ],
        )
        self.assertIn("v", retained_inputs(s, batch)[0])
        return s

    def test_english_audio_requires_transcript(self):
        self.make_transcript_store()

    def test_empty_retained_comment_does_not_block_video_label(self):
        s = self.make_transcript_store()
        s.batch({"id": "2026-W40"}, "test")
        s.write("2026-W40", [record("comments", "2026-W40", "blank", {
            "comment_id": "blank", "video_id": "v", "text_original": ""
        }, "v")])

        class Fake:
            cfg = {"model": "test"}

            def translate(self, text):
                raise AssertionError("Empty comment must not be translated")

            def request(self, text, prompt, shape, kind):
                result = label()
                result["comments"] = []
                return {"parsed": result, "model_name": "test",
                        "model_version": "test",
                        "classification_timestamp": "2026-10-04T00:00:00Z"}

        self.assertEqual(retained_inputs(s, "2026-W40")[1], [])
        report = reclassify(s, "2026-W40", Fake())
        self.assertEqual(report["classified_videos"], 1)
        self.assertEqual(report["classified_comments"], 0)
        self.assertEqual(report["failures"], [])

    def test_restart_does_not_reclassify_or_collect(self):
        s = self.make_transcript_store()
        s.batch({"id": "2026-W40"}, "test")

        class Fake:
            cfg = {"model": "test"}
            calls = 0

            def request(self, text, prompt, shape, kind):
                self.calls += 1
                x = label()
                x["comments"] = []
                return {
                    "parsed": x,
                    "model_name": "test",
                    "model_version": "test",
                    "classification_timestamp": "2026-10-04T00:00:00Z",
                }

        fake = Fake()
        with patch(
            "eiim.services.YouTube", side_effect=AssertionError("No collection")
        ):
            a = reclassify(s, "2026-W40", fake)
            fake.cfg["model"] = "changed-after-completion"
            b = reclassify(s, "2026-W40", fake)
        self.assertEqual(fake.calls, 1)
        self.assertEqual(a["classified_videos"], 1)
        self.assertFalse(b["new_source_collection"])

    def test_targeted_saved_text_classifies_only_requested_video(self):
        s = self.make_transcript_store()
        s.batch({"id": "2026-W40"}, "test")
        for table in ("candidate_videos", "sampled_videos", "pipeline_runs"):
            for row in s.read(table):
                if row["video_id"] != "v":
                    continue
                payload = copy.deepcopy(row["payload"])
                if payload.get("video_id") == "v":
                    payload["video_id"] = "v2"
                if payload.get("english_access_video_id") == "v":
                    payload["english_access_video_id"] = "v2"
                s.write("2026-W40", [record(table, "2026-W40", row["id"] + "2", payload, "v2")])

        class Fake:
            cfg = {"model": "test"}
            calls = 0

            def request(self, text, prompt, shape, kind):
                self.calls += 1
                result = label()
                result["comments"] = []
                return {"parsed": result, "model_name": "test", "model_version": "test",
                        "classification_timestamp": "2026-10-04T00:00:00Z"}

        fake = Fake()
        result = reclassify(s, "2026-W40", fake, video_ids=("v2",))
        self.assertEqual(fake.calls, 1)
        self.assertEqual(result["targeted_classified"], 1)
        self.assertEqual(result["targeted_video_ids"], ["v2"])
        self.assertEqual(result["classified_videos"], 1)
        with self.assertRaisesRegex(ValueError, "lack retained usable English text"):
            reclassify(s, "2026-W40", fake, video_ids=("missing",))

    def test_newly_retained_comment_reclassifies_only_its_existing_video(self):
        s = self.make_transcript_store()
        s.batch({"id": "2026-W40"}, "test")

        class Fake:
            cfg = {"model": "test"}
            calls = 0

            def request(self, text, prompt, shape, kind):
                self.calls += 1
                if kind == "hybrid":
                    x = label()
                    x["comments"] = []
                else:
                    doc = json.loads(text)
                    x = {"comments": [
                        {**label()["comments"][0], "comment_id": c["comment_id"]}
                        for c in doc["comments"]
                    ]}
                return {"parsed": x, "model_name": "test", "model_version": "test",
                        "classification_timestamp": "2026-10-04T00:00:00Z"}

        fake = Fake()
        first = reclassify(s, "2026-W40", fake)
        s.write("2026-W40", [
            record("comments", "2026-W40", "comment:c", {
                "comment_id": "c", "video_id": "v", "text_original": "That attack is awful"
            }, "v"),
            record("pipeline_runs", "2026-W40", "translation:c", {
                "comment_translation_id": "c", "text_english": "That attack is awful",
                "translation_version": "english-comment-1.1"
            }, "v"),
        ])
        second = reclassify(s, "2026-W40", fake)
        self.assertEqual(first["classified_comments"], 0)
        self.assertEqual(second["classified_comments"], 1)
        self.assertEqual(fake.calls, 3)


class SpeechGroundingPolicyTests(unittest.TestCase):
    def speech_store(self, provider="faster-whisper"):
        from test_audio_transcripts import SPEECH
        from eiim.audio_transcripts import english_result
        batch = "2026-W52"
        store = MemoryStore()
        store.batch({"id": batch}, "test")
        source = {"video_id": "v", "title": "France prepares defence", "original_audio_language": "en-US"}
        access = english_result(source, dict(SPEECH, language="el", segments=[
            {"text": document()["sections"][0]["text"], "start": 1, "end": 19}
        ]))
        access.update(caption_provider=provider, original_language="en-US", language_basis="publisher_audio_metadata")
        store.write(batch, [record("candidate_videos", batch, "v", source, "v"),
                            record("sampled_videos", batch, "v", {"selected_for_sample": True}, "v"),
                            record("pipeline_runs", batch, "access", access, "v")])
        return store, batch

    def test_new_pipeline_uses_detected_language_and_retains_source_then_skips_completed(self):
        from eiim.hybrid import SPEECH_EVIDENCE_POLICY
        from eiim.hybrid_public import export_public
        from tempfile import TemporaryDirectory
        from pathlib import Path
        store, batch = self.speech_store()
        class Fake:
            cfg = {"model": "test"}
            calls = 0
            def request(self, text, prompt, shape, kind):
                self.calls += 1
                doc = json.loads(text)
                assert doc["original_audio_language"] == "el"
                assert doc["narrative_evidence_policy"] == SPEECH_EVIDENCE_POLICY
                assert self.cfg["prompt_version"] == "hybrid-framing-1.8"
                result = label();result["comments"] = []
                return {"parsed": result, "model_name": "test", "model_version": "test",
                        "classification_timestamp": "2026-12-27T00:00:00Z"}
        fake = Fake()
        self.assertEqual(reclassify(store, batch, fake)["classified_videos"], 1)
        self.assertEqual(reclassify(store, batch, fake)["classified_videos"], 1)
        self.assertEqual(fake.calls, 1)
        self.assertEqual(next(r for r in store.read("pipeline_runs", batch) if r["id"] == "access")["payload"]["original_language"], "en-US")
        with TemporaryDirectory() as folder:
            target = Path(folder)/"data.json";export_public(store, target)
            video = json.loads(target.read_text())["videos"][0]
        self.assertEqual(video["original_language"], "el")
        self.assertEqual(video["classification_version"], "hybrid-framing-1.8")
        self.assertEqual(video["narrative_evidence_policy"], SPEECH_EVIDENCE_POLICY)

    def test_caption_only_new_source_cannot_reach_a_paid_classifier(self):
        store, batch = self.speech_store(provider="youtube_captions")
        class Fake:
            cfg = {"model": "test"}
            def request(self, *_):
                raise AssertionError("Whisper source evidence must be verified first")
        report = reclassify(store, batch, Fake())
        self.assertEqual(report["classified_videos"], 0)
        self.assertEqual(report["coverage"]["awaiting_transcripts"], 1)

    def test_new_cohorts_cannot_select_metadata_as_narrative_evidence(self):
        from eiim.hybrid import SPEECH_EVIDENCE_POLICY, video_schema
        doc = document()
        doc.update(narrative_evidence_policy=SPEECH_EVIDENCE_POLICY)
        doc["sections"].append({"id": "title", "text": "A country is under attack"})
        choices = video_schema(doc)['properties']['evidence']['properties']['source_id']['enum']
        self.assertNotIn("title", choices)
        for field in ["relevance", "role", "viewpoint", "reference"]:
            x = label()
            target = {"relevance": x["evidence"], "role": x["roles"][0]["evidence"],
                      "viewpoint": x["viewpoints"][0]["evidence"],
                      "reference": x["content_reference"]["evidence"]}[field]
            target.update(source_id="title", quote="A country is under attack")
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "require English transcript evidence"):
                validate_label(x, doc)
        self.assertEqual(validate_label(label(), doc)["relevance"], "related")

    def test_legacy_and_completed_labels_remain_supported_without_rekeying(self):
        from eiim.hybrid import classification_version, SUPPORTED_VERSIONS
        self.assertEqual(classification_version("2026-W51"), "hybrid-framing-1.7")
        self.assertEqual(classification_version("2026-W52"), "hybrid-framing-1.8")
        self.assertEqual(classification_version("2027-W01"), "hybrid-framing-1.8")
        self.assertIn("hybrid-framing-1.7", SUPPORTED_VERSIONS)

    def test_fresh_whisper_input_is_eligible_and_uses_measured_language(self):
        from eiim.language_access import classification_access, usable_english_transcript
        from eiim.reclassification import evidence_input
        from test_audio_transcripts import VIDEO, SPEECH
        from eiim.audio_transcripts import english_result
        access = english_result(dict(VIDEO, original_audio_language="en-US"), dict(SPEECH, language="el"))
        # The active older worker can also hand off its complete1.1envelopes safely.
        access.update(original_language="en-US", language_basis="publisher_audio_metadata")
        original = copy.deepcopy(access)
        checked = classification_access("2026-W52", access)
        self.assertTrue(usable_english_transcript(checked))
        self.assertEqual(checked["original_language"], "el")
        self.assertEqual(access, original)
        self.assertEqual(evidence_input(VIDEO, checked)["original_audio_language"], "el")
        self.assertEqual(classification_access("2026-W51", access), original)

    def test_qwen_fallback_requires_confirmed_whisper_failure_and_aligned_english(self):
        from eiim.audio_transcripts import english_result
        from eiim.language_access import classification_access, usable_english_transcript
        from eiim.reclassification import evidence_input
        from test_audio_transcripts import VIDEO, SPEECH
        access = english_result(VIDEO, dict(SPEECH, language="en"))
        access.update(caption_provider="qwen3-asr", transcription_model="Qwen/Qwen3-ASR-0.6B",
                      whisper_failure_record="failure-id", whisper_detected_language="en")
        validation = access["transcript_validation"]
        validation.update(qwen_validation="validated_local_english", alignment_model="Qwen/Qwen3-ForcedAligner-0.6B")
        validation["speech_coverage"]["uncovered_seconds"] = 0
        checked = classification_access("2026-W52", access)
        self.assertTrue(usable_english_transcript(checked))
        self.assertEqual(evidence_input(VIDEO, checked)["transcript_provenance"]["language_basis"],
                         "qwen_whisper_language_agreement")
        for changes in ({"whisper_failure_record": ""}, {"whisper_detected_language": "de"},
                        {"transcription_language_probability": 0.1}, {"transcript_complete": False},
                        {"transcript_validation": {}}, {"caption_translation": "whisper_translation"}):
            self.assertFalse(usable_english_transcript(classification_access("2026-W52", dict(access, **changes))))

    def test_alternate_word_timing_requires_every_source_word(self):
        from eiim.audio_transcripts import english_result
        from eiim.language_access import classification_access, usable_english_transcript
        from test_audio_transcripts import VIDEO, SPEECH
        access = english_result(VIDEO, dict(SPEECH, language="en"))
        access.update(caption_provider="qwen3-asr", transcription_model="Qwen/Qwen3-ASR-0.6B",
                      whisper_failure_record="failure-id", whisper_detected_language="en")
        v = access["transcript_validation"]
        v.update(qwen_validation="validated_local_english", alignment_model="Systran/faster-whisper-medium",
                 timing_witness="Systran/faster-whisper-medium", matched_timing_words=2, timing_word_count=2)
        v["speech_coverage"]["uncovered_seconds"] = 0
        self.assertTrue(usable_english_transcript(classification_access("2026-W52", access)))
        for key, value in (("matched_timing_words",1),("timing_witness",""),("timing_word_count",True)):
            bad = dict(access, transcript_validation=dict(v, **{key:value}))
            self.assertFalse(usable_english_transcript(classification_access("2026-W52", bad)))

    def test_caption_only_and_uncertain_whisper_stay_pending_for_new_cohort(self):
        from eiim.language_access import classification_access, usable_english_transcript
        from test_audio_transcripts import VIDEO, SPEECH
        from eiim.audio_transcripts import english_result
        access = english_result(VIDEO, SPEECH)
        for changes in [{"caption_provider": "youtube_captions"},
                        {"transcription_language_probability": .2},
                        {"transcription_language_probability": None},
                        {"transcript_complete": False}]:
            with self.subTest(changes=changes):
                candidate = {**access, **changes}
                self.assertFalse(usable_english_transcript(classification_access("2026-W52", candidate)))
                self.assertTrue(classification_access("2026-W52", candidate)["whisper_verification_required"])
        self.assertTrue(usable_english_transcript(classification_access("2026-W51", {**access, "caption_provider": "youtube_captions"})))

    def test_legacy_source_document_retains_its_original_provenance_shape(self):
        from eiim.reclassification import evidence_input
        from test_audio_transcripts import VIDEO, SPEECH
        from eiim.audio_transcripts import english_result
        from eiim.language_access import classification_access
        access = english_result(VIDEO, SPEECH)
        legacy = evidence_input(VIDEO, classification_access("2026-W51", access))["transcript_provenance"]
        self.assertNotIn("publisher_declared_language", legacy)
        future = evidence_input(VIDEO, classification_access("2026-W52", access))["transcript_provenance"]
        self.assertEqual(future["language_basis"], "whisper_language_detection")


class EngagementTests(unittest.TestCase):
    def test_missing_is_not_zero(self):
        from eiim.engagement import engagement

        m = engagement(
            {
                "raw_api_response": {
                    "statistics": {"viewCount": "100", "commentCount": "0"}
                }
            }
        )
        self.assertIsNone(m["likes"])
        self.assertIsNone(m["shares"])
        self.assertEqual(m["total_comments"], 0)
        self.assertEqual(m["comments_per_1000_views"], 0)
        self.assertIsNone(m["likes_per_1000_views"])
        self.assertIsNone(
            engagement(
                {
                    "raw_api_response": {
                        "statistics": {"viewCount": "0", "likeCount": "4"}
                    }
                }
            )["likes_per_1000_views"]
        )

    def test_counter_refresh_preserves_source_and_uses_actual_snapshot(self):
        from eiim.hybrid import refresh_engagement
        from eiim.engagement import engagement

        s = HybridTests().make_transcript_store()
        old = copy.deepcopy(s.read("candidate_videos"))

        class API:
            def get(self, resource, **kw):
                assert (
                    resource == "videos"
                    and kw["id"] == "v"
                    and kw["part"] == "statistics"
                )
                return {
                    "items": [
                        {
                            "id": "v",
                            "statistics": {"viewCount": "123", "likeCount": "4"},
                        }
                    ]
                }

        refresh_engagement(s, "2026-W40", API())
        source = retained_inputs(s, "2026-W40")[0]["v"][0]
        self.assertEqual(engagement(source)["views"], 123)
        self.assertIsNone(engagement(source)["total_comments"])
        self.assertEqual(s.read("candidate_videos"), old)
        self.assertFalse(s.read("comments"))

    def test_timestamp_and_age(self):
        from eiim.engagement import engagement

        m = engagement(
            {
                "published_at": "2026-10-01T00:00:00Z",
                "retrieved_at": "2026-10-02T00:00:00Z",
                "raw_api_response": {
                    "statistics": {"viewCount": "200", "likeCount": "10"}
                },
            }
        )
        self.assertEqual(m["age_hours_at_capture"], 24)
        self.assertEqual(m["likes_per_1000_views"], 50)


class HumanReviewTests(unittest.TestCase):
    def review(self):
        from eiim.hybrid import VERSION
        from eiim.hybrid_review import video_values
        from eiim.core import digest

        p = {"label": label()}
        row = {"payload": p, "payload_hash": digest(p)}
        values = video_values(p["label"])
        item = {
            "version": VERSION,
            "queue_hash": row["payload_hash"],
            "reviewer": "Tester",
            "reviewed_at": "2026-10-04T00:00:00Z",
            "basis": "english_transcript",
            "item_type": "hybrid_video",
            "human_label": values,
            "decisions": {k: "agree" for k in values},
        }
        return item, row

    def test_all_fields_explicit_and_hash_bound(self):
        from eiim.hybrid_review import validate_review

        item, row = self.review()
        validate_review(item, row)
        item["decisions"].pop("relevance")
        with self.assertRaises(ValueError):
            validate_review(item, row)
        item, row = self.review()
        item["queue_hash"] = "stale"
        with self.assertRaises(ValueError):
            validate_review(item, row)

    def test_retained_and_new_review_versions_keep_immutable_binding(self):
        from eiim.hybrid_review import validate_review
        from eiim.core import digest

        for version in ["hybrid-framing-1.7", "hybrid-framing-1.8"]:
            with self.subTest(version=version):
                item, row = self.review()
                row["payload"]["hybrid_version"] = version
                row["payload_hash"] = digest(row["payload"])
                item.update(version=version, queue_hash=row["payload_hash"])
                validate_review(item, row)
                item["version"] = ("hybrid-framing-1.8" if version.endswith("1.7")
                                   else "hybrid-framing-1.7")
                with self.assertRaises(ValueError):
                    validate_review(item, row)

    def test_visual_judgment_requires_watching(self):
        from eiim.hybrid_review import validate_review

        item, row = self.review()
        item["human_label"]["execution:mnemonic_devices"] = "absent_after_watching"
        item["decisions"]["execution:mnemonic_devices"] = "disagree"
        with self.assertRaises(ValueError):
            validate_review(item, row)
        item["basis"] = "watched_video"
        validate_review(item, row)

    def test_related_video_can_mark_execution_not_applicable(self):
        from eiim.hybrid_review import validate_review

        item, row = self.review()
        item["human_label"]["execution:comparative"] = "not_applicable"
        item["decisions"]["execution:comparative"] = "disagree"
        validate_review(item, row)

    def test_unrelated_video_keeps_independent_execution_label(self):
        from eiim.hybrid_review import validate_review

        item, row = self.review()
        item["human_label"].update(
            relevance="not_related",
            topics=[],
            roles=[],
            **{"execution:comparative": "present"},
        )
        for key in ["relevance", "topics", "roles", "execution:comparative"]:
            item["decisions"][key] = "disagree"
        validate_review(item, row)

    def test_forged_agreement_rejected(self):
        from eiim.hybrid_review import validate_review

        item, row = self.review()
        item["human_label"]["topics"] = ["energy"]
        with self.assertRaises(ValueError):
            validate_review(item, row)

    def test_public_allowlist_publishes_provisional_ai_without_raw_comments(self):
        from eiim.hybrid_public import export_public
        from eiim.hybrid import VERSION
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from eiim.core import digest

        s = HybridTests().make_transcript_store()
        s.batch({"id": "2026-W40"}, "test")
        p = {
            "hybrid_version": VERSION,
            "video_id": "v",
            "label": label(),
            "classified_at": "2026-10-04T00:00:00Z",
            "model_version": "test",
            "transcript_truncated": False,
        }
        s.write("2026-W40", [record("pipeline_runs", "2026-W40", "hybrid", p, "v")])
        with TemporaryDirectory() as d:
            path = Path(d) / "data.json"
            export_public(s, path)
            out = json.loads(path.read_text())
        self.assertIsNotNone(out["videos"][0]["label"])
        self.assertEqual(out["videos"][0]["classification_status"], "ai_provisional")
        self.assertEqual(out["videos"][0]["responses"]["total"], 1)
        self.assertEqual(out["videos"][0]["responses"]["human_reviewed"], 0)
        self.assertNotIn("This attack is awful", json.dumps(out))
        self.assertEqual(out["collection"]["classified_comments"], 1)


class SourceSelectedCitationTests(unittest.TestCase):
    def test_video_schema_cannot_generate_paraphrased_evidence(self):
        from eiim.hybrid import video_schema
        shape = video_schema(document())
        evidence = shape['properties']['content_reference']['properties']['evidence']
        self.assertEqual(evidence['required'], ['source_id'])
        self.assertEqual(set(evidence['properties']), {'source_id'})
        self.assertEqual(evidence['properties']['source_id']['enum'], ['', 'transcript:0'])

    def test_source_choices_do_not_duplicate_unbounded_transcripts_or_large_enums(self):
        from eiim.hybrid import video_schema, materialize_video_evidence
        doc = document();doc['sections'].append({'id':'transcript','text':doc['sections'][0]['text']})
        choices = video_schema(doc)['properties']['evidence']['properties']['source_id']['enum']
        self.assertNotIn('transcript', choices)
        with self.assertRaisesRegex(ValueError, 'specific transcript section'):
            materialize_video_evidence({'evidence':{'source_id':'transcript'}}, doc)
        many = {'sections':[{'id':f'transcript:{n}','text':'Exact text.'} for n in range(101)]}
        self.assertNotIn('enum', video_schema(many)['properties']['evidence']['properties']['source_id'])
        with self.assertRaisesRegex(ValueError, 'Unknown video evidence'):
            materialize_video_evidence({'evidence':{'source_id':'transcript:999'}}, many)

    def test_provider_selected_source_is_materialized_once_and_cached(self):
        import io
        from unittest.mock import Mock
        from eiim.services import Classifier
        from eiim.hybrid import video_schema
        doc = document();doc['comments'] = []
        raw = label();raw['comments'] = []
        def select(node):
            if isinstance(node, dict):
                if set(node) == {'quote', 'source_id'}:
                    del node['quote']
                for child in list(node.values()):select(child)
            elif isinstance(node, list):
                for child in node:select(child)
        select(raw)
        response = {'model':'fixture','usage':{},'choices':[{'finish_reason':'stop',
                    'message':{'content':json.dumps(raw)}}]}
        with patch.dict('os.environ', OPENAI_API_KEY='fixture'):
            classifier = Classifier(MemoryStore(), 'test', Mock())
        with patch('eiim.services.urllib.request.urlopen', return_value=io.BytesIO(json.dumps(response).encode())) as request:
            result = classifier.request(json.dumps(doc), 'fixture', video_schema(doc), 'hybrid')
            cached = classifier.request(json.dumps(doc), 'fixture', video_schema(doc), 'hybrid')
        self.assertEqual(request.call_count, 1)
        self.assertEqual(result, cached)
        self.assertEqual(result['parsed']['content_reference']['evidence']['quote'], doc['sections'][0]['text'])
        self.assertNotIn('quote', raw['content_reference']['evidence'])

    def test_selected_citations_materialize_before_all_original_guards(self):
        from eiim.hybrid import materialize_video_evidence
        raw = label()
        raw['evidence'] = {'source_id': 'transcript:0'}
        raw['content_reference']['evidence'] = {'source_id': 'transcript:0'}
        before = copy.deepcopy(raw)
        result = validate_label(materialize_video_evidence(raw, document()), document())
        self.assertEqual(result['evidence']['quote'], document()['sections'][0]['text'])
        self.assertEqual(raw, before)
        raw['content_reference']['evidence'] = {'source_id': 'unknown'}
        with self.assertRaisesRegex(ValueError, 'Unknown video evidence'):
            materialize_video_evidence(raw, document())
        raw['content_reference']['evidence'] = {'source_id': ''}
        with self.assertRaisesRegex(ValueError, 'exact evidence quotation is required'):
            validate_label(materialize_video_evidence(raw, document()), document())

    def test_legacy_paraphrase_and_nontranscript_execution_are_still_rejected(self):
        from eiim.hybrid import materialize_video_evidence
        raw = label()
        raw['content_reference']['evidence'] = {'source_id': 'transcript:0', 'quote': 'We prepare defence.'}
        with self.assertRaisesRegex(ValueError, 'quotation not found'):
            validate_label(materialize_video_evidence(raw, document()), document())
        doc = document();doc['sections'].append({'id':'title','text':'We must prepare our defence.'})
        raw = label()
        raw['execution'][0].update(status='present', evidence={'source_id':'title'})
        with self.assertRaisesRegex(ValueError, 'Execution requires transcript evidence'):
            validate_label(materialize_video_evidence(raw, doc), doc)


class StagedCommentTests(unittest.TestCase):
    def test_video_stage_cannot_classify_calibration_comments(self):
        from eiim.hybrid import video_input, video_schema
        source = {"sections": [{"id": "transcript", "text": "Current evidence"}],
                  "comments": [{"comment_id": "current", "text_english": "Current comment"}],
                  "calibration_examples": {"videos": [{"title": "Reviewed video"}],
                                           "comments": [{"text_english": "Unrelated housing comment"}]}}
        doc = video_input(source)
        self.assertEqual(doc["comments"], [])
        self.assertEqual(doc["calibration_examples"]["comments"], [])
        self.assertEqual(doc["sections"], source["sections"])
        self.assertEqual(len(doc["calibration_examples"]["videos"]), 1)
        self.assertEqual(len(source["comments"]), 1)
        self.assertEqual(len(source["calibration_examples"]["comments"]), 1)
        self.assertEqual(video_schema()["properties"]["comments"]["maxItems"], 0)

    def test_video_stage_bounds_long_transcript_without_changing_source(self):
        from eiim.hybrid import video_input, VIDEO_TRANSCRIPT_CHAR_LIMIT

        sections = [{"id": "title", "text": "A long programme"}]
        sections.extend(
            {"id": f"transcript:{n}", "text": (str(n) + " exact words ") * 80}
            for n in range(40)
        )
        sections.append(
            {
                "id": "transcript",
                "text": " ".join(s["text"] for s in sections[1:]),
            }
        )
        source = {
            "sections": sections,
            "comments": [],
            "calibration_examples": {"videos": [], "comments": []},
            "transcript_truncated": False,
            "transcript_segments_included": 40,
        }

        compact = video_input(source)

        segment_text = [
            s["text"]
            for s in compact["sections"]
            if s["id"].startswith("transcript:")
        ]
        self.assertLessEqual(
            sum(map(len, segment_text)), VIDEO_TRANSCRIPT_CHAR_LIMIT + len(segment_text[-1])
        )
        self.assertLess(len(segment_text), 40)
        self.assertTrue(compact["transcript_truncated"])
        self.assertEqual(compact["transcript_segments_included"], len(segment_text))
        self.assertEqual(
            next(s["text"] for s in compact["sections"] if s["id"] == "transcript"),
            " ".join(segment_text),
        )
        self.assertEqual(len(source["sections"]), 42)
        self.assertFalse(source["transcript_truncated"])


    def test_comments_batched_independently_and_coverage_preserved(self):
        s = HybridTests().make_transcript_store()
        s.batch({"id": "2026-W40"}, "test")
        records = []
        for n in range(7):
            cid = "c" + str(n)
            records += [
                record(
                    "comments",
                    "2026-W40",
                    cid,
                    {
                        "comment_id": cid,
                        "video_id": "v",
                        "text_original": "That attack is awful",
                    },
                    "v",
                ),
                record(
                    "pipeline_runs",
                    "2026-W40",
                    "translation:" + cid,
                    {
                        "comment_translation_id": cid,
                        "text_english": "That attack is awful",
                        "translation_version": "english-comment-1.1",
                    },
                    "v",
                ),
            ]
        s.write("2026-W40", records)
        s.write(
            "2026-W40",
            [
                record(
                    "pipeline_runs",
                    "2026-W40",
                    "reviewer-context",
                    {
                        "reviewer_context_video_id": "v",
                        "reviewer": "Test",
                        "basis": "watched",
                        "recorded_at": "2026-10-05T00:00:00Z",
                        "observation": "The speaker is a named official.",
                    },
                    "v",
                )
            ],
        )

        class Fake:
            cfg = {"model": "test"}
            sizes = []

            def request(self, text, prompt, shape, kind):
                doc = json.loads(text)
                assert (
                    doc["reviewer_context"]["observation"]
                    == "The speaker is a named official."
                )
                if kind == "hybrid":
                    assert "VIEWPOINT STRUCTURE" in prompt and "entertainment:" in prompt
                    assert shape["properties"]["comments"]["maxItems"] == 0
                    assert doc["calibration_examples"]["comments"] == []
                    self.sizes.append(("video", len(doc["comments"])))
                    x = label()
                    x["comments"] = []
                else:
                    self.sizes.append(("comments", len(doc["comments"])))
                    assert "stance" not in doc
                    assert doc["sections"] and doc["content_reference"]["summary"]
                    x = {
                        "comments": [
                            {**label()["comments"][0], "comment_id": c["comment_id"]}
                            for c in doc["comments"]
                        ]
                    }
                return {
                    "parsed": x,
                    "model_name": "test",
                    "model_version": "test",
                    "classification_timestamp": "2026-10-04T00:00:00Z",
                }

        f = Fake()
        result = reclassify(s, "2026-W40", f)
        self.assertEqual(f.sizes, [("video", 0), ("comments", 5), ("comments", 2)])
        self.assertEqual(result["classified_comments"], 7)

    def test_missing_ids_rejected_without_losing_other_results(self):
        from eiim.hybrid import validate_comments

        doc = {
            "content_reference": label()["content_reference"],
            "comments": [{"comment_id": "c"}, {"comment_id": "d"}],
        }
        with self.assertRaises(ValueError):
            validate_comments({"comments": label()["comments"]}, doc)


class PublicationAuditTests(unittest.TestCase):
    def test_random_audit_unlocks_ai_labels_without_claiming_individual_review(self):
        from eiim.hybrid import VERSION
        from eiim.hybrid_review import video_values
        from eiim.hybrid_public import export_public
        from tempfile import TemporaryDirectory
        from pathlib import Path

        s = HybridTests().make_transcript_store()
        s.batch({"id": "2026-W40"}, "test")
        rows = []
        for vid in ["v", "other"]:
            if vid != "v":
                for t in ["candidate_videos", "sampled_videos", "pipeline_runs"]:
                    for r in list(s.read(t, "2026-W40")):
                        p = copy.deepcopy(r["payload"])
                        p["video_id"] = vid
                        if "english_access_video_id" in p:
                            p["english_access_video_id"] = vid
                        rows.append(record(t, "2026-W40", r["id"] + ":other", p, vid))
            p = {
                "hybrid_version": VERSION,
                "video_id": vid,
                "label": label(),
                "classified_at": "2026-10-04T00:00:00Z",
                "model_version": "test",
                "transcript_truncated": False,
            }
            rows.append(record("pipeline_runs", "2026-W40", "label:" + vid, p, vid))
        s.write("2026-W40", rows)
        with TemporaryDirectory() as before_review:
            pending_path = Path(before_review) / "data.json"
            export_public(s, pending_path)
            provisional = json.loads(pending_path.read_text())
            self.assertEqual(provisional["collection"]["reviewed_videos"], 0)
            self.assertTrue(all(v["label"] for v in provisional["videos"]))
            self.assertFalse(provisional["human_review_required_for_classification"])
        q = next(r for r in s.read("pipeline_runs") if r["id"] == "label:v")
        h = {
            "version": VERSION,
            "hybrid_version": VERSION,
            "queue_record_id": q["id"],
            "queue_hash": q["payload_hash"],
            "reviewer": "Test",
            "reviewed_at": "2026-10-04T00:00:00Z",
            "basis": "english_transcript",
            "item_type": "hybrid_video",
            "human_label": video_values(label()),
            "decisions": {k: "agree" for k in video_values(label())},
            "review_status": "complete",
        }
        s.write(
            "2026-W40", [record("human_validation", "2026-W40", "review:v", h, "v")]
        )
        with (
            TemporaryDirectory() as d,
            patch(
                "eiim.hybrid_public.sample_plan",
                return_value={"target": 1, "selected_video_ids": ["v"]},
            ),
        ):
            p = Path(d) / "data.json"
            export_public(s, p)
            out = json.loads(p.read_text())
        self.assertTrue(out["batches"][0]["audit_complete"])
        other = next(x for x in out["videos"] if x["id"] == "other")
        self.assertEqual(other["classification_status"], "ai_coded_sample_audited")
        self.assertIsNotNone(other["label"])
        self.assertEqual(out["collection"]["reviewed_videos"], 1)
        self.assertEqual(out["history"][0]["reviewed_videos"], 1)
        s.tables["human_validation"].clear()
        with TemporaryDirectory() as d:
            p = Path(d) / "data.json"
            export_public(s, p)
            after_retention = json.loads(p.read_text())
        self.assertEqual(after_retention["collection"]["reviewed_videos"], 0)
        self.assertEqual(after_retention["history"][0]["reviewed_videos"], 1)

    def test_review_history_preserves_archived_confirmations(self):
        from eiim.hybrid_public import _reviewed_video_history

        batches = [
            {"id": "2026-W40"},
            {"id": "2026-W41", "public_summary": {"sampled_videos": 351}},
            {"id": "2026-W42", "public_summary": {"sampled_videos": 367}},
            {"id": "2026-W43", "public_summary": {"reviewed_videos": 7}},
            {"id": "2026-W47", "public_summary": {"reviewed_videos": 15}},
        ]
        self.assertEqual(_reviewed_video_history(batches, 47), 69)

    def test_audit_target_grows_after_new_sources_are_classified(self):
        from eiim.hybrid_public import _audit_progress

        rows = {str(i): {"id": str(i)} for i in range(15)}
        reviews = {
            str(i): {"review_assignment": {"selected": True, "target": 15}}
            for i in range(15)
        }
        plan = {"target": 16, "selected_video_ids": list(rows)}
        self.assertEqual(_audit_progress(plan, rows, reviews), (16, 15))
        plan["target"] = 14
        self.assertEqual(_audit_progress(plan, rows, reviews), (15, 15))
