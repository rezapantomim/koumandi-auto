"""Voice experiments on the approved Gemini chunks in the Actions voice cache (no Gemini request, nothing is published).

python tools/voice_lab.py brand            # cut the brand sentence out of approved takes -> work/lab/brand_*.wav
python tools/voice_lab.py whisper <model>  # does Whisper (offline) find unscripted Persian speech? clean vs. spoiled audio
"""
import difflib, hashlib, json, pathlib, re, subprocess, sys, time
import numpy as np, soundfile as sf
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pipeline import tts
from pipeline.common import CFG

EPISODES = ('L-20261225-hammer-feather-moon', 'L-20261223-eye-blind-spot-v2')
OUT = ROOT / 'work' / 'lab'


def chunks():
    """Approved takes still in the cache: (episode, chunk number, lines, wav path)."""
    gc = CFG['voice']['gemini']
    for ep_id in EPISODES:
        ep = json.loads((ROOT / 'archive' / f'{ep_id}.json').read_text(encoding='utf-8'))
        says = [tts.spoken(b.get('say') or b['text']) for s in ep['scenes'] for b in s['beats']]
        for c, idx in enumerate(tts._chunks(says, int(gc.get('chunk_words', 260)))):
            lines = [says[i] for i in idx]
            sig = '|'.join([gc.get('voice', ''), gc.get('style', ''), '\n'.join(lines)])
            f = tts.TTS_CACHE / (hashlib.sha1(sig.encode('utf-8')).hexdigest() + '.wav')
            print(ep_id, 'chunk', c, len(lines), 'lines', 'in cache' if f.exists() else 'NOT in cache', flush=True)
            if f.exists():
                yield ep_id, c, lines, f


def brand():
    n = 0
    for ep_id, c, lines, f in chunks():
        for i, s in enumerate(lines):
            if tts.strip_marks(s).split() != tts.strip_marks(CFG['voice']['fixed_line']['say']).split():
                continue
            audio, _ = tts._load(f)
            starts = json.loads(f.with_suffix('.starts.json').read_text(encoding='utf-8'))
            a = tts.cut_beats(audio, tts.aligned_cuts(audio, starts, len(lines)))[i]
            n += 1; sf.write(OUT / f'brand_{n}.wav', a, tts.SR, subtype='PCM_16')
            print(f'brand_{n}.wav from {ep_id}: {len(a) / tts.SR:.2f}s')


def norm(t):
    t = tts.strip_marks(t).replace('ي', 'ی').replace('ك', 'ک').replace('‌', '')
    return re.sub(r'[^\w\s]', ' ', t).split()


def score(heard, lines):
    """-> (share of script letters found, longest run of heard words that the script does not have)"""
    want = norm(' '.join(lines)); a, b = ''.join(want), ''.join(heard)
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    found = sum(x.size for x in m.get_matching_blocks()) / max(1, len(a))
    extra = max([(j2 - j1) - (i2 - i1) for op, i1, i2, j1, j2 in m.get_opcodes() if op in ('insert', 'replace')] + [0])
    return found, extra


def pcm16k(f):
    """Decoded with ffmpeg: faster-whisper's own file reader breaks with the newest PyAV."""
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(f), '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def whisper(model):
    from faster_whisper import WhisperModel
    w = WhisperModel(model, device='cpu', compute_type='int8', cpu_threads=4)
    got = list(chunks())
    hear = lambda f: norm(' '.join(s.text for s in w.transcribe(pcm16k(f), language='fa', beam_size=1, condition_on_previous_text=False)[0]))
    for k, (ep_id, c, lines, f) in enumerate(got[:3]):
        a, _ = tts._load(f)
        other, _ = tts._load(got[(k + 3) % len(got)][3])
        cut = int(len(a) * 0.5); alien = other[tts.SR * 5: tts.SR * 11]           # 6 s of speech from another script
        cases = {'clean': a, 'extra at start': np.concatenate([alien, a]), 'extra in the middle': np.concatenate([a[:cut], alien, a[cut:]])}
        for name, x in cases.items():
            p = OUT / 'case.wav'; sf.write(p, x, tts.SR); t = time.time(); h = hear(p)
            found, extra = score(h, lines)
            print(f'{model} | {ep_id[11:]} chunk {c} | {name}: script found {found:.0%}, longest extra run {extra} letters, {len(x) / tts.SR:.0f}s audio in {time.time() - t:.0f}s', flush=True)


if __name__ == '__main__':
    OUT.mkdir(parents=True, exist_ok=True)
    brand() if sys.argv[1] == 'brand' else whisper(sys.argv[2])
