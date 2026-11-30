"""Sayward model bake-off: same clips, same normalisation, one engine per process.

usage: python qa/model-bakeoff.py ENGINE OUT.json
  ENGINE: whisper-<size>-<cuda|cpu>, parakeet-<int8|fp32>-<cuda|cpu> (raw onnx-asr),
          sayward-parakeet (Sayward's own path: int16 WAV -> dictation.parakeet.Transcriber; set SAYWARD_SRC)
Clips: every 26th utterance of LibriSpeech test-clean by id (101 clips, 40 speakers) as
$STT_BAKEOFF/data/clips/<id>.flac + refs.txt, plus 60 s and 180 s concatenations and 3 s of silence.
"""
import json, os, re, resource, subprocess, sys, threading, time
from pathlib import Path
import numpy as np

ROOT = Path(os.environ.get('STT_BAKEOFF', Path.home()/'.cache/stt-bakeoff'))  # data/clips, models/
THREADS = 12  # Sayward Config.threads


def clips():
    d = ROOT/'data/clips'  # every 26th test-clean utterance by id (101 clips, 40 speakers)
    return [(uid, d/f'{uid}.flac', text) for uid, text in (l.split(' ', 1) for l in (d/'refs.txt').read_text().splitlines())]


def load(path):
    import av
    with av.open(str(path)) as c:
        r = av.AudioResampler(format='s16', layout='mono', rate=16000)
        parts = [f.to_ndarray().reshape(-1) for fr in c.decode(audio=0) for f in r.resample(fr)]
    return (np.concatenate(parts).astype(np.float32) / 32768.0)


class VRAM(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True); self.peak = 0; self.run_ = True
    def run(self):
        pid = str(os.getpid())
        while self.run_:
            try:
                out = subprocess.run(['nvidia-smi', '--query-compute-apps=pid,used_memory', '--format=csv,noheader,nounits'],
                                     capture_output=True, text=True, timeout=3).stdout
                for line in out.splitlines():
                    p, m = [x.strip() for x in line.split(',')]
                    if p == pid: self.peak = max(self.peak, int(m))
            except Exception: pass
            time.sleep(0.1)


def engine(name):
    if name == 'sayward-parakeet':  # Sayward's real path: int16 WAV file -> VAD spans -> Parakeet
        import tempfile, wave
        sys.path.insert(0, os.environ['SAYWARD_SRC'])
        from dictation import parakeet as P
        from dictation.parakeet import Transcriber
        if os.environ.get('VAD_SILENCE_MS'): P.VAD['min_silence_duration_ms'] = int(os.environ['VAD_SILENCE_MS'])
        t = Transcriber(ROOT/'models'/os.environ.get('PK_DIR','sayward-fp32'), THREADS)
        def run(audio):
            with tempfile.NamedTemporaryFile(suffix='.wav') as f:
                with wave.open(f.name, 'wb') as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                    w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
                return t.transcribe(f.name)
        return run
    kind, variant, device = name.split('-', 2) if name.startswith('parakeet') else (name.split('-')[0], '-'.join(name.split('-')[1:-1]), name.split('-')[-1])
    if kind == 'whisper':
        from faster_whisper import WhisperModel
        m = WhisperModel(variant, device=device, compute_type='int8_float16' if device == 'cuda' else 'int8',
                         download_root=os.path.expanduser('~/.cache/system-dictation/models') if variant == 'medium' else str(ROOT/'models'),
                         cpu_threads=THREADS, num_workers=1)
        def run(audio):
            seg, _ = m.transcribe(audio, beam_size=5, vad_filter=True, language='en', condition_on_previous_text=False)
            return ' '.join(s.text.strip() for s in seg).strip()
        return run
    import onnx_asr, onnxruntime as ort
    opts = ort.SessionOptions(); opts.intra_op_num_threads = THREADS; opts.inter_op_num_threads = 1
    providers = ['CUDAExecutionProvider', 'CPUExecutionProvider'] if device == 'cuda' else ['CPUExecutionProvider']
    m = onnx_asr.load_model('nemo-parakeet-tdt-0.6b-v3', path=str(ROOT/'models'/os.environ.get('PK_DIR','parakeet-onnx')),
                            quantization=None if variant == 'fp32' else variant, providers=providers, sess_options=opts)
    return lambda audio: m.recognize(audio, sample_rate=16000)


def norm(s):
    s = s.lower().replace('-', ' ')
    s = re.sub(r"[^a-z0-9' ]", ' ', s)
    return ' '.join(s.split())


def main(name, out):
    vram = VRAM(); vram.start()
    items = clips()
    audio = {uid: load(p) for uid, p, _ in items}
    t = time.perf_counter(); run = engine(name); load_s = time.perf_counter() - t
    run(audio[items[0][0]])  # warm-up, excluded
    rows = []
    for uid, _, ref in items:
        t = time.perf_counter(); hyp = run(audio[uid]); dt = time.perf_counter() - t
        rows.append(dict(id=uid, seconds=len(audio[uid])/16000, latency=dt, ref=ref, hyp=hyp))
    joined = np.concatenate([audio[u] for u, _, _ in items])
    long = {}
    for length in (60, 180):
        t = time.perf_counter()
        try: text = run(joined[:length*16000]); err = None
        except Exception as e: text, err = '', str(e)
        long[length] = dict(latency=time.perf_counter() - t, words=len(text.split()), error=err)
    silence = run(np.zeros(16000*3, np.float32))
    vram.run_ = False; time.sleep(0.2)
    import jiwer
    wer = jiwer.wer([norm(r['ref']) for r in rows], [norm(r['hyp']) for r in rows])
    lat = sorted(r['latency'] for r in rows)
    result = dict(engine=name, clips=len(rows), audio_s=sum(r['seconds'] for r in rows), wer=wer, load_s=load_s,
                  latency_mean=sum(lat)/len(lat), latency_p50=lat[len(lat)//2], latency_p95=lat[int(len(lat)*.95)],
                  rtf=sum(lat)/sum(r['seconds'] for r in rows), long=long, silence=silence,
                  peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024, peak_vram_mb=vram.peak, rows=rows)
    Path(out).write_text(json.dumps(result, indent=1))
    print(json.dumps({k: v for k, v in result.items() if k != 'rows'}))


if __name__ == '__main__':
    main(*sys.argv[1:])
