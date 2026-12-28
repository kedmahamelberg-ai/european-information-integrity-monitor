# English transcript validation and local model trial

On 25 October 2026, a paired local trial used seven previously failed W43 videos
and two previously successful controls. Each source audio was downloaded once;
both multilingual Whisper models used that same audio, CPU int8, two threads,
English translation mode, and the same repaired validation. No source evidence
was sent to Supabase or a paid transcription API during the comparison.

| Previously recorded result | Tested | Small accepted | Medium accepted |
| --- | ---: | ---: | ---: |
| Incomplete transcript | 3 | 3 | 3 |
| Uncertain language | 2 | 0 | 0 |
| No usable speech | 2 | 0 | 0 |
| Successful controls | 2 | 2 | 2 |
| Total | 9 | 5 | 5 |

The recovered examples included Russian (104 seconds), Bulgarian (170 seconds)
and English (472 seconds). Controls included English and Spanish. Medium took
148 seconds on the longer English source, within the existing 900-second worker
limit. Its median runtime on accepted cases was approximately 2.6 times small's.
An uncertain-language 91-minute source remained rejected; language uncertainty
now stops decoding before spending the whole worker budget on ineligible text.

This small, deliberately selected trial demonstrates successful local operation
and no eligibility regression on these cases, not a measured semantic-accuracy
advantage or a population-wide recovery rate. Both models recovered the same
three failed sources after validation repair. At the researcher's request,
`medium` is now the single default audio model. There is no small-to-medium
second pass. Human review remains necessary for automatic translations.

## Required evidence checks

- Full downloaded audio duration must agree with the source duration, allowing
  only metadata/encoding precision (0.75 to 2 seconds depending on duration).
- Translation must run in `translate` mode with English output provenance.
- Detected source-language confidence must remain at least 0.6.
- Every detected speech interval must be covered by accepted timestamped text,
  allowing 250 ms segment timestamp precision. Missing beginnings, middles and
  endings remain ineligible.
- Low-confidence or repetitive speech is unresolved evidence, not silence.
  Silence is ignored only when VAD and Whisper's joint silence/confidence
  evidence agree. Confident words at quiet boundaries are retained.
- Short complete utterances no longer need an arbitrary 20 words. Empty,
  degenerate repetitive, or implausibly sparse output still cannot qualify.
- A decoder error, partial download, uncertain language, rejected speech segment
  or uncovered speech span cannot produce an eligible full transcript.

The evidence includes validation diagnostics and the actual model used.
`transcript_complete=false` still blocks classification and publication. Existing
human corrections and already stored evidence are not rewritten by this change.

## Language detection and failure diagnosis

The December W52 recovery exposed a mismatch between faster-whisper's default
0.5 language-detection stopping threshold and the Monitor's 0.6 acceptance
threshold. Worker 1.3 explicitly uses 0.6 for both and examines at most five
30-second speech windows when the opening window is uncertain. This remains
one bounded local medium-model translation pass. A low-confidence result is
still rejected, and this change does not establish that every older language
failure is recoverable.

Rejected results now retain finite duration and language measurements, segment
counts and the invalid segment index where available. Worker failures retain
the exit status and whether a result was produced. Diagnostic metadata excludes
source text, exception messages and stderr. This supports diagnosis without
changing completeness gates, replaying held sources or rewriting saved evidence.

## Prospective Monitor policy from 2026-W52

New video cohorts require complete local multilingual Whisper evidence before
narrative classification. Publisher language tags and caption-only text cannot
substitute for measured speech-language detection. Detection confidence remains
at least 0.6 and every existing duration, coverage, quarantine and English-output
gate remains. The detected language is authoritative; the publisher's declaration
is retained separately and disagreement is explicit. Whisper supplies speech and
translation, not narrative labels, speaker identity, music or visual judgments.

The new framing 1.8 policy requires transcript evidence for relevance, entity
roles, viewpoints and the content reference. Metadata remains available for
context and country identification. Earlier retained cohorts keep framing 1.7
request identities and human decisions. No prompt upgrade replays their failures.
Complete older-worker Whisper envelopes can be validated for the new cohort
without changing their immutable stored text or interrupting an active worker.
Public video records expose their individual classification version and policy.

## Operational bounds

The duration-aware worker limit (900 seconds minimum, up to 3,600 seconds),
four-hour recovery session, access cooldowns,
process lock, PID-bound stay-awake guard and five-record import groups remain.
Model files are cached locally. Test audio and cookie copies are removed after
the comparison; complete accepted evidence follows the existing private
30-day retained-batch policy. Install Mac runtime changes only with the recovery
lock free. The local test does not start a collection, classification or database
import job.
