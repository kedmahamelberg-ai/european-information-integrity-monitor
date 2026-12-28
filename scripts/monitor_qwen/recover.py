"""Run a bounded fallback on explicit retained video IDs using the existing Mac recovery lock."""
import argparse
import datetime as dt
import fcntl
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from validation import compare

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--checkout',type=Path,required=True)
    parser.add_argument('--qwen-python',type=Path,required=True)
    parser.add_argument('--snapshot',type=Path,required=True)
    parser.add_argument('--batch',required=True)
    parser.add_argument('--seconds',type=int,required=True,choices=range(1,14401),metavar='1..14400')
    parser.add_argument('ids',nargs='+')
    args=parser.parse_args()
    root=args.checkout.resolve()
    sys.path[:0]=[str(root),str(root/'src')]
    from scripts import local_recovery as lr
    from eiim.audio_transcripts import download_public_audio, speech_coverage
    from eiim.language_access import usable_english_transcript, classification_access
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import get_speech_timestamps,VadOptions
    import numpy as np
    p=lr.PRIVATE.resolve()
    os.umask(0o077)
    batch=args.batch
    now=dt.datetime.now(dt.timezone.utc)
    snapshot=json.loads(args.snapshot.read_text())
    age=now-dt.datetime.fromisoformat(snapshot['as_of'])
    if not lr.retained(batch,now.date()) or not dt.timedelta(minutes=-5)<=age<=dt.timedelta(days=1):
        raise SystemExit('Fresh retained inventory required')
    sample={s['id']:s for s in snapshot['inventory'] if s['batch']==batch}
    if not set(args.ids)<=sample.keys():raise SystemExit('Outside retained sample')
    deadline=time.monotonic()+args.seconds
    with (p/'local-recovery.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for prior_file in (*p.glob('qwen-fallback-????-W??.jsonl'), *p.glob('qwen-handoff-????-W??.jsonl')):
            prior_batch=prior_file.stem.rsplit('-',2)[-2:]
            prior_batch='-'.join(prior_batch)
            if not lr.retained(prior_batch,now.date()):
                prior_file.unlink()
        lr.verify_audio_preflight()
        lr.keep_mac_awake()
        latest={};saved=set()
        for line in (p/'recovered-audio.jsonl').open():
            r=json.loads(line)['record']
            if r['batch_id']==batch:
                latest[r['video_id']]=r
                if usable_english_transcript(classification_access(batch,r['payload'])):saved.add(r['video_id'])
        ledger=p/('qwen-fallback-'+batch+'.jsonl')
        attempts=list(map(json.loads,ledger.read_text().splitlines())) if ledger.exists() else []
        transient={'AudioDownloadUnavailable','AudioAccessBlocked','AudioLiveOrUpcoming'}
        done={a['whisper_record'] for a in attempts if a['status'] not in transient
              or now-dt.datetime.fromisoformat(a['checked_at']) < dt.timedelta(days=1)}
        saved.update(a['video_id'] for a in attempts if a.get('complete') is True)
        for vid in dict.fromkeys(args.ids):
            if time.monotonic()>=deadline:break
            old=latest.get(vid)
            if (not old or not old['payload'].get('failure_reason') or old['id'] in done
                or vid in saved or sample[vid]['caption_state']=='saved'):continue
            base=dict(batch=batch,video_id=vid,whisper_record=old['id'],whisper_failure=old['payload']['failure_reason'],
                      checked_at=dt.datetime.now(dt.timezone.utc).isoformat(),complete=False)
            with tempfile.TemporaryDirectory(prefix='monitor-qwen-') as name:
                folder=Path(name)
                print(vid, 'starting local fallback', flush=True)
                download=download_public_audio(vid,folder)
                if download.get('failure_reason'):
                    base['status']=download['failure_reason']
                else:
                    wave=decode_audio(download['path'],sampling_rate=16000)
                    duration=len(wave)/16000
                    full=abs(duration-download['duration'])<=max(.75,min(2,download['duration']*.002))
                    spans=get_speech_timestamps(wave,VadOptions(min_silence_duration_ms=500,speech_pad_ms=0))
                    regions=[{'start':x['start']/16000,'end':x['end']/16000} for x in spans]
                    if not full:
                        base['status']='duration_mismatch'
                    else:
                        np.save(folder/'wave.npy',wave)
                        (folder/'regions.json').write_text(json.dumps(regions))
                        try:
                            remaining=max(1,int(deadline-time.monotonic()))
                            proc=subprocess.run([str(args.qwen_python),str(Path(__file__).with_name('infer.py')),
                                name,str(p/'qwen-models')],env=dict(os.environ,HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',OMP_NUM_THREADS='2'),
                                capture_output=True,text=True,timeout=min(remaining,3600,max(900,math.ceil(duration*2))))
                        except subprocess.TimeoutExpired:
                            print('Time bound reached; source remains pending',flush=True)
                            return
                        if proc.returncode:
                            # An installation or runtime failure is systemic. Stop before writing any source cooldown.
                            safe=[line for line in proc.stderr.splitlines() if line.startswith(('ImportError:','ModuleNotFoundError:','RuntimeError:','AttributeError:','TypeError:','ValueError:','OSError:','FileNotFoundError:'))]
                            print('Runtime failure:',(safe[-1] if safe else str(proc.returncode))[:350],flush=True)
                            raise SystemExit(2)
                        result=json.loads((folder/'candidate.json').read_text())
                        words=result['words']
                        valid_times=bool(words) and all(0<=w['start']<w['end']<=duration+.25 for w in words) and all(a['start']<=b['start'] for a,b in zip(words,words[1:]))
                        coverage=speech_coverage(regions,words) if valid_times else {}
                        status=compare(result,old['payload'],coverage,duration)
                        base.update(candidate=result,audio_duration=duration,expected_duration=download['duration'],
                                    coverage=coverage,status=status,complete=(status=='validated_local_english'))
            with ledger.open('a') as f:
                f.write(json.dumps(base,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
            print(vid,base['status'],flush=True)
            if base['status']=='AudioAccessBlocked':
                break
if __name__=='__main__':main()
