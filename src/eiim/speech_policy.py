"""Prospective speech-source policy; retained earlier cohorts keep their inputs."""
import re

START_BATCH = "2026-W52"
POLICY = "verified_english_speech_v1"


def whisper_required(batch):
    return bool(re.fullmatch(r"\d{4}-W\d{2}", batch) and batch >= START_BATCH)
