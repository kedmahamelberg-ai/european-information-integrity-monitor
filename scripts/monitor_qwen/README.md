# Monitor speech recovery on the Mac

Use local Whisper first. Use Qwen3-ASR for retained spoken videos where Whisper failed to produce a complete English transcript. The Sunday recovery and Monday catch-up share this rule and the existing four-hour Mac session budget.

Run the worker with an isolated checkout of current Monitor main, the recovery checkout's private directory linked at its root, and a fresh collection inventory. Pass the sampled video IDs with recorded Whisper failures. Select speech sources and exclude music performances and recordings. Use the existing recovery environment for audio access and the separate private Qwen environment for offline inference.

```sh
export EIIM_YOUTUBE_COOKIE_FILE="$private_dir/cookies.txt"
"$recovery_python" "$fallback_dir/recover.py" \
  --checkout "$monitor_checkout" --snapshot "$private_dir/collection-inventory.json" \
  --qwen-python "$private_dir/qwen-runtime/bin/python" --batch "$batch" \
  --seconds "$remaining_session_seconds" -- "${failed_spoken_ids[@]}"
```

The worker acquires the shared recovery lock. It skips completed sources, matches attempts to immutable Whisper failure IDs, and stops on an access block or runtime failure. Full audio is transient. The private per-batch ledger records the ASR model, English translations, aligned source words, speech coverage and a disposition. Expired batch ledgers are removed on the next retained run. Use the existing retention cleanup at the weekly checkpoints as well.

Recognition uses Qwen/Qwen3-ASR-0.6B (revision 5eb144179a02acc5e5ba31e748d22b0cf3e303b0). Word timing uses Qwen/Qwen3-ForcedAligner-0.6B (c7cbfc2048c462b0d63a45797104fc9db3ad62b7). Non-English speech uses the local facebook/m2m100_418M translator where supported. Runtime packages include qwen-asr 0.0.6, transformers 4.57.6 and sentencepiece 0.2.3. All model calls run on the Mac.

Only validated local results can proceed to the existing saved-text classification handoff. Retain the actual recognition and translation provider for every handoff. Awaiting audio review, failed alignment, unidentified language and incomplete coverage remain private.

If a Qwen word collapses to a point on the aligner's 80 ms timestamp grid, the worker measures a second set of source-word times on the recording using cached multilingual Whisper medium. Only confident, sequentially matching words close to the original acoustic anchors can replace their timestamps. For languages outside the Qwen aligner, the independent recognizer must reproduce the whole normalized source word sequence. Verification still requires positive ordered intervals, complete detected speech coverage, measured language agreement and English evidence. The ledger records native timing failures and the source of repaired timestamps. Older generic timing holds are eligible for one pass with the revised method.

On an Apple Silicon Mac with PyTorch Metal support, the warm recognizer uses the local GPU in float32. Set `EIIM_QWEN_DEVICE=cpu` to select the CPU. A Metal inference error retries the same audio window on CPU and keeps that session on CPU. Source timing, the independent Whisper check and translation use their existing implementations. Each candidate records the recognition devices actually used. Before timing a new candidate, the worker checks the source language and English wording against the saved Whisper evidence. A failed comparison retains the candidate for review and defers timing until the evidence changes.
