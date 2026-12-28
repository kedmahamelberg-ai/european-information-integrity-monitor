"""Offline Qwen speech recognition, English translation and source word alignment."""
import json
import os
import sys
from pathlib import Path

import numpy as np
import torch
from timing_refinement import refine_points
from validation import independent_reference_hold
from qwen_asr import Qwen3ASRModel, Qwen3ForcedAligner

LANG = dict(zip(
    'Chinese English Cantonese Arabic German French Spanish Portuguese Indonesian Italian Korean Russian Thai Vietnamese Japanese Turkish Hindi Malay Dutch Swedish Danish Finnish Polish Czech Filipino Persian Greek Hungarian Macedonian Romanian'.split(),
    'zh en yue ar de fr es pt id it ko ru th vi ja tr hi ms nl sv da fi pl cs fil fa el hu mk ro'.split()))
ALIGN = {'en', 'zh', 'yue', 'fr', 'de', 'it', 'ja', 'ko', 'pt', 'ru', 'es'}
RATE = 16000


def chunks(samples, regions):
    """Cover every sample once, preferring a pause before each two-minute cut."""
    cuts = [(a['end'] + b['start']) / 2 for a, b in zip(regions, regions[1:])]
    start = 0
    while start < samples:
        end = min(start + 120 * RATE, samples)
        if end < samples:
            end = max((round(t * RATE) for t in cuts if end - 30 * RATE < t * RATE <= end),
                      default=end)
        yield start, end
        start = end


def translate(parts, path):
    from transformers import M2M100ForConditionalGeneration, M2M100Tokenizer

    tokenizer = M2M100Tokenizer.from_pretrained(str(path))
    engine = M2M100ForConditionalGeneration.from_pretrained(str(path)).eval()
    for part in parts:
        code = part['source_language']
        if code == 'en' or not part['source_text']:
            continue
        lang = 'tl' if code == 'fil' else code
        if lang not in tokenizer.lang_code_to_id:
            return 'translation_language_unavailable'
        tokenizer.src_lang = lang
        encoded = tokenizer(part['source_text'], return_tensors='pt')
        if encoded.input_ids.shape[1] > engine.config.max_position_embeddings - 2:
            return 'translation_input_limit'
        seq = engine.generate(**encoded, forced_bos_token_id=tokenizer.get_lang_id('en'),
                              max_new_tokens=512, num_beams=3)[0]
        if seq[-1].item() != tokenizer.eos_token_id or len(seq) >= 513:
            return 'translation_output_limit'
        part['english'] = tokenizer.decode(seq, skip_special_tokens=True).strip()
    return None


def load_asr(models, options):
    return Qwen3ASRModel.from_pretrained(str(models / 'Qwen3-ASR-0.6B'), **options,
                                        max_inference_batch_size=1, max_new_tokens=2048)


class LocalRecognizer:
    """Keep one recognizer warm and retry the same audio on CPU if Metal fails."""

    def __init__(self, models, options):
        self.models = models
        self.options = options
        self.model = None
        self.device = 'cpu'
        if os.environ.get('EIIM_QWEN_DEVICE', 'auto') != 'cpu' and torch.backends.mps.is_available():
            torch.mps.set_per_process_memory_fraction(.65)
            self.device = 'mps'

    def _transcribe(self, audio):
        if self.model is None:
            self.model = load_asr(self.models, dict(self.options, device_map=self.device))
        return self.model.transcribe(audio=audio)

    def transcribe(self, audio):
        try:
            return self._transcribe(audio)
        except (RuntimeError, NotImplementedError, MemoryError):
            if self.device != 'mps':
                raise
        # Release the failed call's traceback and tensors before the CPU retry.
        import gc
        self.model = None
        self.device = 'cpu'
        gc.collect()
        torch.mps.empty_cache()
        return self._transcribe(audio)


@torch.inference_mode()
def run(folder, models, asr, options):
    wave = np.load(folder / 'wave.npy', allow_pickle=False, mmap_mode='r')
    regions = json.loads((folder / 'regions.json').read_text())
    parts = []
    devices = set()
    windows = list(chunks(len(wave), regions))
    for start, end in windows:
        result = asr.transcribe(audio=(np.array(wave[start:end]), RATE))[0]
        devices.add(asr.device)
        code = LANG.get(result.language, 'und')
        text = result.text.strip()
        parts.append(dict(language=result.language, source_language=code, source_text=text,
                          english=text if code == 'en' else ''))
    if asr.device == 'mps':
        # Leave shared memory available to the CPU translator and word aligner.
        torch.mps.empty_cache()
    spoken = [part for part in parts if part['source_text']]
    languages = {part['source_language'] for part in spoken}
    data = dict(model='Qwen/Qwen3-ASR-0.6B', source_language=next(iter(languages)) if len(languages)==1 else 'und',
                segments=parts, english='', translation_model=None, words=[], recognition_devices=sorted(devices))
    if not spoken:
        return dict(data, status='no_recognized_speech')
    if 'und' in languages:
        return dict(data, status='language_unverified')
    if languages - {'en'}:
        error = translate(parts, models / 'm2m100_418M')
        if error:
            return dict(data, status=error)
        data['translation_model'] = 'facebook/m2m100_418M'
    data['english'] = ' '.join(part['english'] for part in spoken)
    reference = folder / 'reference.json'
    if reference.is_file():
        hold = independent_reference_hold(data, json.loads(reference.read_text()))
        if hold:
            return dict(data, status=hold, timing_deferred=True)
    if languages - ALIGN:
        return dict(data, status='alignment_unavailable')
    aligner = Qwen3ForcedAligner.from_pretrained(str(models / 'Qwen3-ForcedAligner-0.6B'), **options)
    for (start, end), part in zip(windows, parts):
        if not part['source_text']:
            continue
        aligned = aligner.align(audio=(np.array(wave[start:end]), RATE), text=part['source_text'],
                                language=part['language'])[0]
        if not aligned.items:
            return dict(data, status='alignment_empty')
        words = [dict(text=item.text, start=start/RATE + item.start_time,
                      end=start/RATE + item.end_time) for item in aligned.items]
        data.setdefault('first_pass_words', []).extend(words)
        if any(w['start']==w['end'] for w in words):
            words = refine_points(aligner, wave, words, part['language'])
        part.update(start=words[0]['start'], end=words[-1]['end'], word_count=len(words))
        data['words'].extend(words)
    return dict(data, status='aligned')


if __name__ == '__main__':
    os.umask(0o077)
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    options = dict(dtype=torch.float32, device_map='cpu', attn_implementation='eager')
    if sys.argv[1] == '--serve':
        import socket
        models = Path(sys.argv[2])
        with socket.socket(fileno=int(sys.argv[3])) as channel:
            asr = LocalRecognizer(models, options)
            for line in sys.stdin:
                work = Path(line.rstrip('\n'))
                (work / 'candidate.json').write_text(json.dumps(run(work, models, asr, options)))
                channel.sendall(b'1')
    else:
        work, models = map(Path, sys.argv[1:])
        (work / 'candidate.json').write_text(json.dumps(run(work, models, LocalRecognizer(models, options), options)))
