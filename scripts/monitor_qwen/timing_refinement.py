"""Measure quantized word boundaries in their original acoustic context."""

RATE = 16000


def refine_points(aligner, wave, words, language):
    """Measure collapsed intervals again on a local excerpt with nearby acoustic anchors."""
    import numpy as np
    repaired = list(words)
    pending = [i for i,w in enumerate(words) if w['start'] == w['end']]
    while pending:
        center = pending[0]
        lo, hi = max(0,center-5), min(len(words),center+6)
        pending = [i for i in pending if i >= hi]
        start = max(0, int((words[lo]['start']-.4)*RATE))
        end = min(len(wave), int((words[hi-1]['end']+.4)*RATE))
        if end <= start or end-start > 15*RATE:
            continue
        # A half-grid prefix changes the aligner's quantization origin. Only the
        # returned acoustic measurements are mapped back to the source timeline.
        pad = round(.04*RATE)
        audio = np.pad(np.array(wave[start:end]), (pad, 0))
        phrase = ' '.join(w['text'] for w in words[lo:hi])
        aligned = aligner.align(audio=(audio,RATE), text=phrase, language=language)[0].items
        if [item.text for item in aligned] != [w['text'] for w in words[lo:hi]]:
            continue
        offset = (start-pad)/RATE
        observed = [dict(text=item.text, start=offset+item.start_time, end=offset+item.end_time)
                    for item in aligned]
        anchors = sum(1 for old,new in zip(words[lo:hi],observed)
                      if old['end']>old['start'] and new['end']>new['start']
                      and max(abs(new[k]-old[k]) for k in ('start','end')) <= .24)
        if anchors < 2:
            continue
        for i,new in enumerate(observed,lo):
            old = words[i]
            if (old['start']==old['end'] and 0 <= new['start'] < new['end'] <= len(wave)/RATE+.25
                    and max(abs(new[k]-old[k]) for k in ('start','end')) <= .25):
                repaired[i] = new
    return repaired


