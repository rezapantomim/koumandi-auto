"""Narration: Edge TTS (free, fa-IR-FaridNeural) with word timings; Piper (free, offline) as fallback.

Persian pronunciation: config/lexicon_fa.json fixes names and loanwords on whole words; homographs are diacritized by the
writer in each beat's `say` field. Diacritics are stripped again for the on-screen captions.

voice(ep, out_dir) -> (wav_path, timeline) where timeline = list of beats with start/end seconds and word timings.
Quiz Shorts: a silent countdown (quiz.countdown_s) is inserted after the first beat (the question).
"""
import asyncio, hashlib, json, os, pathlib, re, shutil, subprocess, sys, time, urllib.request
import numpy as np, soundfile as sf
from .common import CFG, ROOT, sh, load

HARAKAT = re.compile('[ً-ْٰ]')         # fatha, kasra, damma, tanwin, sukun, shadda, superscript alef
_LEX = None


def strip_marks(s):
    return HARAKAT.sub('', s)


_DIAC = re.compile(r'[ً-ْٰ‌\s]')
_REGISTER = {('یه', 'یک'), ('کوچیک', 'کوچک'), ('اینجوری', 'اینطوری'), ('چی', 'چه')}


def _register_only(issue):
    """True when the voice only read the colloquial word in its formal form (or the reverse): style, not a wrong word."""
    a, b = (_DIAC.sub('', str(issue.get(k, ''))) for k in ('word', 'heard'))
    if not a or not b or a == b:                       # same letters, other vowels = a real mistake
        return False
    for x, y in ((a, b), (b, a)):
        if (x, y) in _REGISTER or y == x + 'د' or y == x.replace('ون', 'ان') or y == x.replace('ونه', 'انه'):
            return True
    return False


def lexicon():
    global _LEX
    if _LEX is None:
        _LEX = (load(CFG['voice'].get('lexicon', 'config/lexicon_fa.json'), {}) or {}).get('words', {})
    return _LEX


def spoken(text):
    """Apply the fixed-pronunciation lexicon on whole words (Persian letters, ZWNJ and diacritics count as word letters)."""
    for w, say in sorted(lexicon().items(), key=lambda x: -len(x[0])):
        text = re.sub(r'(?<![\w‌ً-ْ])' + re.escape(w) + r'(?![\w‌ً-ْ])', say, text)
    return text


# approved Gemini chunks, reused when a build is re-run (Actions keeps this folder with actions/cache)
TTS_CACHE = pathlib.Path(os.environ.get('KOUMANDI_TTS_CACHE') or ROOT / 'work' / 'tts-cache')

SR = 48000
GAP_BEAT, GAP_SCENE = 0.22, 0.55


async def _edge_async(text, voice, rate, mp3):
    import edge_tts
    try:
        com = edge_tts.Communicate(text, voice, rate=rate, boundary='WordBoundary')
    except TypeError:                                   # older edge-tts: word boundaries are the default
        com = edge_tts.Communicate(text, voice, rate=rate)
    words = []
    with open(mp3, 'wb') as f:
        async for ch in com.stream():
            if ch['type'] == 'audio':
                f.write(ch['data'])
            elif ch['type'] == 'WordBoundary':
                words.append({'w': ch['text'], 't0': ch['offset'] / 1e7, 't1': (ch['offset'] + ch['duration']) / 1e7})
    return words


def _edge(text, mp3, voice, rate):
    for attempt in range(4):
        try:
            return asyncio.run(_edge_async(text, voice, rate, mp3))
        except Exception as e:
            print('edge-tts retry', attempt, e, file=sys.stderr)
    raise RuntimeError('edge-tts failed 4 times')


def _piper(text, wav):
    fb = CFG['voice']['fallback']; name = fb['model']
    d = ROOT / 'work/piper'; d.mkdir(parents=True, exist_ok=True)
    lang, voice, q = name.split('-')                      # tr_TR, fahrettin, medium
    base = f'https://huggingface.co/rhasspy/piper-voices/resolve/main/{lang.split("_")[0]}/{lang}/{voice}/{q}/{name}.onnx'
    for suf in ('', '.json'):
        f = d / f'{name}.onnx{suf}'
        if not f.exists():
            urllib.request.urlretrieve(base + suf, f)
    subprocess.run([sys.executable, '-m', 'piper', '-m', str(d / f'{name}.onnx'), '-f', str(wav)], input=text.encode('utf8'), check=True)


def _load(path):
    """Decode any audio file to mono float32 at SR via ffmpeg."""
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-'],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.float32).copy()
    nz = np.where(np.abs(a) > 0.01)[0]                    # trim leading/trailing silence, keep 40 ms
    if len(nz):
        a = a[max(0, nz[0] - int(0.04 * SR)): nz[-1] + int(0.08 * SR)]
    return a, (nz[0] - int(0.04 * SR)) / SR if len(nz) else 0.0


def _even_words(text, dur):
    ws = text.split(); total = sum(len(w) for w in ws) or 1; t = 0.0; out = []
    for w in ws:
        d = dur * len(w) / total; out.append({'w': w, 't0': t, 't1': t + d}); t += d
    return out


EL_API = 'https://api.elevenlabs.io/v1'


def _el_key():
    key = (os.environ.get('ELEVENLABS_API_KEY') or '').strip()
    if not key:
        raise RuntimeError('ELEVENLABS_API_KEY is not set')
    return key


def el_remaining():
    """Characters left in the ElevenLabs plan this month."""
    import requests
    r = requests.get(f'{EL_API}/user/subscription', headers={'xi-api-key': _el_key()}, timeout=30)
    if r.status_code >= 400:
        d = (r.json() if 'json' in r.headers.get('content-type', '') else {}).get('detail') or {}
        raise RuntimeError(f'ElevenLabs key check {r.status_code}: {d.get("status")} - {d.get("message")}' if isinstance(d, dict) else f'ElevenLabs key check {r.status_code}: {str(d)[:200]}')
    s = r.json()
    return s['character_limit'] - s['character_count']


def el_budget_check(ep):
    """Refuse (before spending anything) when the plan cannot cover this episode plus the reserve - never run into overage."""
    el = CFG['voice']['elevenlabs']
    if not el.get('voice_id'):
        raise RuntimeError('config/channel.json voice.elevenlabs.voice_id is not set (owner picks the voice)')
    need = sum(len(spoken(b.get('say') or b['text'])) for s in ep['scenes'] for b in s['beats'])
    left = el_remaining()
    if left - need < el.get('reserve_chars', 0):
        raise RuntimeError(f'ElevenLabs: {need} characters needed, {left} left this month (reserve {el.get("reserve_chars", 0)}) -> not voiced')
    return need, left


def has_eleven():
    return bool(os.environ.get('ELEVENLABS_API_KEY'))


def _eleven_speak(text, wav):
    """One chunk of the episode in the owner's ElevenLabs voice (several beats at once keep the intonation natural)."""
    import requests
    el = CFG['voice']['elevenlabs']
    body = {'text': text, 'model_id': el['model'], 'language_code': CFG['channel']['language']}
    if el.get('settings'):
        body['voice_settings'] = el['settings']
    for attempt in range(3):
        r = requests.post(f'{EL_API}/text-to-speech/{el["voice_id"]}', params={'output_format': 'mp3_44100_128'},
                          headers={'xi-api-key': _el_key()}, json=body, timeout=300)
        if r.status_code < 500 and r.status_code != 429:
            break
        print('elevenlabs retry', attempt, r.status_code, file=sys.stderr); time.sleep(20 * (attempt + 1))
    if r.status_code >= 400:
        raise RuntimeError(f'ElevenLabs {r.status_code}: {r.text[:300]}')
    mp3 = pathlib.Path(wav).with_suffix('.mp3'); mp3.write_bytes(r.content)
    sh('ffmpeg', '-v', 'error', '-y', '-i', str(mp3), '-ac', '1', '-ar', '32000', str(wav))   # small enough for the check request (20 MB)
    print(f'elevenlabs: {len(text)} characters, charged {r.headers.get("character-cost", "?")}', file=sys.stderr)


def _chunks(says, max_words):
    """Consecutive beat groups of at most max_words words (one Gemini request each)."""
    out, cur, n = [], [], 0
    for i, s in enumerate(says):
        w = len(s.split())
        if cur and n + w > max_words:
            out.append(cur); cur, n = [], 0
        cur.append(i); n += w
    return out + ([cur] if cur else [])


def _trim(a):
    nz = np.where(np.abs(a) > 0.01)[0]
    return a[max(0, nz[0] - int(0.04 * SR)): nz[-1] + int(0.08 * SR)] if len(nz) else a


def _pauses(audio):
    """(mid seconds, length seconds) of every quiet stretch >= 0.12 s."""
    hop = int(0.02 * SR)
    rms = np.sqrt(np.convolve(audio ** 2, np.ones(hop) / hop, mode='same'))[::hop]
    thr = max(0.012, np.percentile(rms, 20) * 2.5)
    out, start = [], None
    for k, q in enumerate(np.append(rms < thr, False)):
        if q and start is None:
            start = k
        elif not q and start is not None:
            if (k - start) * 0.02 >= 0.12:
                out.append(((start + k) / 2 * 0.02, (k - start) * 0.02))
            start = None
    return out


def aligned_cuts(audio, starts, n):
    """Beat cuts from the model's line start times, each snapped to the nearest pause (+-0.7 s). None if implausible."""
    total = len(audio) / SR
    if not starts or len(starts) != n or starts[0] > 2.0 or any(b <= a for a, b in zip(starts, starts[1:])) or starts[-1] >= total:
        return None
    P = _pauses(audio); cuts = []
    for s in starts[1:]:
        near = [m for m, ln in P if abs(m - s) <= 0.7 and m < s + 0.3]
        c = min(near, key=lambda m: abs(m - s)) if near else max(0.0, s - 0.08)
        if cuts and c <= cuts[-1] + 0.3:
            c = s
        if cuts and c <= cuts[-1] + 0.3:
            return None
        cuts.append(c)
    return cuts


def cut_beats(audio, cuts):
    bounds = [0.0] + list(cuts) + [len(audio) / SR]
    return [_trim(audio[int(bounds[k] * SR): int(bounds[k + 1] * SR)]) for k in range(len(bounds) - 1)]


def split_at_pauses(audio, texts, return_cuts=False):
    """Cut one chunk of speech into len(texts) beats: expected cut = character share of each beat, snapped to the best
    nearby pause (long pauses preferred). Returns a list of trimmed arrays."""
    n = len(texts)
    if n == 1:
        return [] if return_cuts else [_trim(audio)]
    hop = int(0.02 * SR)
    rms = np.sqrt(np.convolve(audio ** 2, np.ones(hop) / hop, mode='same'))[::hop]
    thr = max(0.012, np.percentile(rms, 20) * 2.5)
    quiet = rms < thr
    pauses, start = [], None                              # (mid seconds, length seconds)
    for k, q in enumerate(np.append(quiet, False)):
        if q and start is None:
            start = k
        elif not q and start is not None:
            ln = (k - start) * 0.02
            if ln >= 0.12:
                pauses.append(((start + k) / 2 * 0.02, ln))
            start = None
    total = len(audio) / SR
    w = np.array([max(1, len(t.replace(' ', ''))) for t in texts], dtype=float)
    exp = w / w.sum() * total                             # expected beat lengths (character share)
    P = [(m, ln) for m, ln in pauses if 0.3 < m < total - 0.3]
    m = len(P)
    if m < n - 1:                                         # not enough pauses: plain proportional cuts
        cuts = list(np.cumsum(exp)[:-1])
    else:
        # global choice of n-1 pauses: minimise sum of squared relative length errors, longer pauses preferred
        pos = [0.0] + [p[0] for p in P]; INF = 1e18
        cost = lambda k, a, b: ((b - a - exp[k]) / exp[k]) ** 2
        D = np.full((n, m + 1), INF); B = np.zeros((n, m + 1), dtype=int)
        for j in range(1, m + 1):                         # first cut at pause j
            D[0][j] = cost(0, 0.0, pos[j]) - 0.3 * P[j - 1][1]
        for k in range(1, n - 1):
            for j in range(k + 1, m + 1):
                best, arg = INF, 0
                for i in range(k, j):
                    if D[k - 1][i] < INF:
                        v = D[k - 1][i] + cost(k, pos[i], pos[j])
                        if v < best:
                            best, arg = v, i
                D[k][j] = best - 0.3 * P[j - 1][1]; B[k][j] = arg
        last = min(range(n - 1, m + 1), key=lambda j: D[n - 2][j] + cost(n - 1, pos[j], total))
        idx = [last]
        for k in range(n - 2, 0, -1):
            idx.append(B[k][idx[-1]])
        cuts = [pos[j] for j in reversed(idx)]
    return list(cuts) if return_cuts else cut_beats(audio, cuts)


def _line_cuts(g, gc, wav, ck, audio, lines, c):
    """Where to cut a chunk into beats: from the check model's line start times (cached next to the approved take),
    falling back to the character-share/pause guess. The guess alone drifts when a chunk has uneven pauses."""
    guess = split_at_pauses(audio, lines, return_cuts=True)
    if len(lines) == 1:
        return []
    side = ck.with_suffix('.starts.json')
    starts = None
    if side.exists() and side.stat().st_size:               # written by _verify_starts for this take
        try: starts = json.loads(side.read_text(encoding='utf-8'))
        except Exception: starts = None
    if starts is None:
        for m in [gc.get('check_model')] + gc.get('check_fallback_models', []):
            try:
                starts = g.line_starts(wav, lines, model=m); break
            except Exception as e:
                print('line timing failed', m, str(e)[:120], file=sys.stderr)
    cuts = aligned_cuts(audio, starts, len(lines)) if starts else None
    if cuts is None:
        got = f'{len(starts)} starts for {len(lines)} lines, first {starts[0]:.1f}s, last {starts[-1]:.1f}s of {len(audio) / SR:.1f}s' if starts else 'none'
        print(f'chunk {c}: no usable line timing ({got}), cutting by pauses', file=sys.stderr)
        return guess
    if ck.exists():
        side.write_text(json.dumps(starts), encoding='utf-8')
    off = max(abs(a - b) for a, b in zip(cuts, guess)) if len(guess) == len(cuts) else -1
    print(f'chunk {c}: cut by line timing; largest difference vs pause guess {off:.1f}s', file=sys.stderr)
    return cuts


def extra_seconds(starts, lines, total, slack=10.0):
    """Independent of the pronunciation verdict: seconds of speech that is not in the script, judged from the line start
    times. 0.0 = clean, None = the times are unusable. Catches a late first line and a line that lasts far too long
    (Dec 2026: ~35 s of English directions were approved by the check model and published)."""
    if not starts or len(starts) != len(lines) or starts[0] < 0 or starts[-1] >= total or any(b <= a for a, b in zip(starts, starts[1:])):
        return None
    if starts[0] > 3.0:
        return starts[0]
    durs = np.diff(list(starts) + [total])
    letters = np.array([max(1, len(t.replace(' ', ''))) for t in lines], dtype=float)
    over = float(np.max(durs - letters * np.median(durs / letters)))
    return over if over > slack else 0.0


def _verify_starts(g, gc, wav, ck, lines, c):
    """Time the lines and return an issue when the audio holds unscripted speech or cannot be verified, else None.
    The accepted times are stored next to the cached take, so cutting needs no second request."""
    side = ck.with_suffix('.starts.json')
    total = len(_load(wav)[0]) / SR
    if side.exists() and ck.exists():
        try:
            if extra_seconds(json.loads(side.read_text(encoding='utf-8')), lines, total) == 0.0:
                return None
        except Exception:
            pass
    side.unlink(missing_ok=True)
    for m in [gc.get('check_model')] + gc.get('check_fallback_models', []):
        try:
            starts = g.line_starts(wav, lines, model=m)
        except Exception as e:
            print('line timing failed', m, str(e)[:120], file=sys.stderr); continue
        extra = extra_seconds(starts, lines, total)
        if extra is None:
            print(f'chunk {c}: unusable line timing from {m}', file=sys.stderr); continue
        if extra:
            return {'word': '(extra speech)', 'heard': f'about {extra:.0f}s that is not in the script', 'note': f'line timing by {m}'}
        side.parent.mkdir(parents=True, exist_ok=True); side.write_text(json.dumps(starts), encoding='utf-8')
        return None
    return {'word': '(unverified)', 'heard': 'no usable line timing', 'note': 'extra speech cannot be ruled out'}


def fixed_clip(level):
    """The approved recording of the brand sentence, brought to the loudness `level` (RMS) of this episode."""
    a, _ = _load(ROOT / CFG['voice']['fixed_line']['wav'])
    gain = level / max(1e-6, _rms(a))
    return a * min(gain, 0.99 / max(1e-6, float(np.max(np.abs(a)))))


def _rms(a):
    loud = a[np.abs(a) > 0.01]
    return float(np.sqrt(np.mean(loud ** 2))) if len(loud) else 0.0


def is_fixed(say):
    """True for the brand sentence, when its approved recording exists."""
    fx = CFG['voice'].get('fixed_line') or {}
    return bool(fx) and strip_marks(say).split() == strip_marks(fx['say']).split() and (ROOT / fx['wav']).exists()


def _gemini_all(says, seg, out_dir, engine='gemini'):
    """Voice the episode; the brand sentence comes from its approved recording, everything else from Gemini."""
    fixed = {i for i, s in enumerate(says) if is_fixed(s)}
    free = [i for i in range(len(says)) if i not in fixed]
    arrays = [None] * len(says)
    for i, a in zip(free, _gemini_voice([says[i] for i in free], seg, out_dir, engine)):
        arrays[i] = a
    if fixed:
        level = float(np.median([_rms(arrays[i]) for i in free]))
        for i in fixed:
            arrays[i] = fixed_clip(level); print(f'beat {i}: approved brand recording', file=sys.stderr)
    return arrays


def _gemini_voice(says, seg, out_dir, engine='gemini'):
    """Voice the episode in a few large Gemini requests (free tier: ~10 requests/day per model), let Gemini listen back to
    each chunk, re-voice a chunk with a mispronounced word (max `retries`), still wrong -> the episode fails. A chunk that
    is much slower than the others (the voice read extra speech, e.g. the English directions) is voiced again. Returns the
    per-beat audio arrays (cut at the line starts)."""
    from . import gemini_tts as g
    gc = CFG['voice']['gemini']
    chunks = list(_chunks(says, int(gc.get('chunk_words', 260))))
    report, takes = [], {}

    def take(c, idx, use_cache=True):
        text = '\n'.join(says[i] for i in idx)
        wav = seg / f'chunk_{c:02d}.wav'
        el = CFG['voice']['elevenlabs']
        sig = '|'.join([el['voice_id'], el['model'], text] if engine == 'elevenlabs' else [gc.get('voice', ''), gc.get('style', ''), text])
        ck = TTS_CACHE / (hashlib.sha1(sig.encode('utf-8')).hexdigest() + '.wav')
        if not use_cache:
            for f in (ck, ck.with_suffix('.starts.json'), wav):
                f.unlink(missing_ok=True)
        lines = [says[i] for i in idx]
        if ck.exists():                                    # a take that already passed the check: no TTS/check quota
            shutil.copyfile(ck, wav)
            bad = _verify_starts(g, gc, wav, ck, lines, c)
            if bad is None:
                print(f'chunk {c}: approved take from cache', file=sys.stderr)
                return wav, ck, []
            print(f'chunk {c}: cached take rejected: {bad}', file=sys.stderr)
            if bad['word'] == '(unverified)':              # models busy or out of quota: keep the take for the next run
                return wav, ck, [bad]
            for f in (ck, wav):
                f.unlink(missing_ok=True)
        best, avoid = None, set()                          # avoid: TTS models that added their own speech to this chunk
        for rnd in range(int(gc.get('retries', 1)) + 1):
            if rnd or not wav.exists():
                if engine == 'elevenlabs':
                    _eleven_speak(text, wav); by = CFG['voice']['elevenlabs']['voice_name']
                else:
                    g.speak(text, wav, avoid=avoid); by = g.LAST_MODEL
                print(f'chunk {c} round {rnd}: voiced by {by}', file=sys.stderr)
            res = None
            for wait in (0, 120, 300, 600):                 # Google 503 'overloaded' can last minutes: wait and try the chain again
                if wait:
                    print(f'all check models failed, retrying in {wait}s', file=sys.stderr); time.sleep(wait)
                transient = False
                for m in [gc.get('check_model')] + gc.get('check_fallback_models', []):
                    try:
                        res = g.check(wav, text, model=m); break
                    except Exception as e:
                        transient = transient or (not isinstance(e, g.QuotaError) and any(x in str(e) for x in (' 500', ' 503', 'timed out')))
                        print('check model failed', m, str(e)[:150], file=sys.stderr)
                if res is not None or not transient:   # only overload/timeouts pass in minutes; quota or 404 do not
                    break
            if res is None:
                raise RuntimeError('pronunciation check unavailable (all check models failed)')
            issues = [x for x in (res.get('issues') or []) if not _register_only(x)]
            if not issues:                                 # the check model alone has approved takes with extra speech
                bad = _verify_starts(g, gc, wav, ck, lines, c)
                issues = [bad] if bad else []
            print(f'chunk {c} round {rnd}: {len(idx)} beats, issues {issues}', file=sys.stderr)
            if best is None or len(issues) < best[0]:      # keep the cleanest take of this chunk
                best = (len(issues), issues); shutil.copyfile(wav, wav.with_suffix('.best.wav'))
            if not issues:                                 # keep it at once: a later quota stop must not lose it
                TTS_CACHE.mkdir(parents=True, exist_ok=True); shutil.copyfile(wav, ck)
                break
            if engine == 'elevenlabs' and all(x.get('word') == '(unverified)' for x in issues):
                TTS_CACHE.mkdir(parents=True, exist_ok=True); shutil.copyfile(wav, ck)   # words are fine, only the check is out of quota:
                break                                      # never pay for the same speech again, the next run verifies this take
            if engine == 'gemini' and g.LAST_MODEL and any('extra speech' in str(x.get('word', '')).lower() for x in issues):
                avoid.add(g.LAST_MODEL)
        if best[0]:
            shutil.copyfile(wav.with_suffix('.best.wav'), wav)
        return wav, ck, best[1]

    def rate(c):                                           # seconds of speech per letter
        audio, _ = _load(takes[c][0])
        letters = sum(len(says[i].replace(' ', '')) for i in chunks[c])
        return len(_trim(audio)) / SR / max(1, letters)

    for c, idx in enumerate(chunks):
        takes[c] = take(c, idx)
    tol = float(gc.get('max_rate_ratio', 1.18))
    for c, idx in enumerate(chunks):
        if len(chunks) < 3:
            break
        others = [rate(k) for k in range(len(chunks)) if k != c]
        r, med = rate(c), float(np.median(others))
        print(f'chunk {c}: {r * 1000:.0f} ms/letter (others {med * 1000:.0f})', file=sys.stderr)
        if r > tol * med:
            print(f'chunk {c} is {r / med:.2f}x slower than the rest: extra speech? voicing it again', file=sys.stderr)
            takes[c] = take(c, idx, use_cache=False)
            if rate(c) > tol * med:
                for f in (takes[c][1], takes[c][1].with_suffix('.starts.json')):
                    f.unlink(missing_ok=True)
                report.append({'word': f'chunk {c}', 'heard': 'extra speech / far too long', 'note': f'{rate(c) / med:.2f}x the normal length'})
    arrays = [None] * len(says)
    for c, idx in enumerate(chunks):
        wav, ck, issues = takes[c]
        report += issues
        if not issues and not any(x.get('word') == f'chunk {c}' for x in report):
            TTS_CACHE.mkdir(parents=True, exist_ok=True)
            if not ck.exists():
                shutil.copyfile(wav, ck)
        audio, _ = _load(wav)
        lines = [says[i] for i in idx]
        for i, part in zip(idx, cut_beats(audio, _line_cuts(g, gc, wav, ck, audio, lines, c))):
            arrays[i] = part
    if report:
        raise RuntimeError('pronunciation still wrong after retries: ' + json.dumps(report, ensure_ascii=False)[:600])
    return arrays


def voice(ep, out_dir):
    out_dir = pathlib.Path(out_dir); seg = out_dir / 'tts'; seg.mkdir(parents=True, exist_ok=True)
    vc = {**CFG['voice']['edge'], **(ep.get('voice') or {})}
    engine = os.environ.get('KOUMANDI_VOICE_ENGINE') or (ep.get('voice') or {}).get('engine') or CFG['voice']['engine']   # local previews: KOUMANDI_VOICE_ENGINE=edge
    if engine == 'elevenlabs' and not has_eleven():
        print('ELEVENLABS_API_KEY is not set: this episode is voiced by Gemini', file=sys.stderr); engine = 'gemini'
    if engine == 'elevenlabs':
        need, left = el_budget_check(ep); print(f'ElevenLabs: {need} chars for this episode, {left} left')
    chunks, timeline, t = [], [], 0.0
    beats = [(si, s, b) for si, s in enumerate(ep['scenes']) for b in s['beats']]
    if engine in ('gemini', 'elevenlabs'):                # Gemini listens back to both
        gwav = _gemini_all([spoken(b.get('say') or b['text']) for _, _, b in beats], seg, out_dir, engine)
    for i, (si, scene, b) in enumerate(beats):
        say = spoken(b.get('say') or b['text'])
        shown = strip_marks(b['text'])
        words = None
        if engine in ('gemini', 'elevenlabs'):            # no word timings -> captions split evenly per beat
            a, lead = gwav[i], 0.0
        if engine == 'edge':
            try:
                mp3 = seg / f'{i:03d}.mp3'
                words = _edge(say, mp3, vc['voice'], vc['rate'])
                a, lead = _load(mp3)
            except Exception as e:
                print('edge failed, falling back to piper:', e, file=sys.stderr); engine = 'piper'
        if engine == 'piper':
            wav = seg / f'{i:03d}.wav'; _piper(say, wav); a, lead = _load(wav)
        dur = len(a) / SR
        if words and len(words) == len(shown.split()):     # same word count -> real timings, shown (undiacritized) words
            words = [{'w': sw, 't0': max(0, w['t0'] - lead), 't1': max(0, w['t1'] - lead)} for sw, w in zip(shown.split(), words)]
        else:
            words = _even_words(shown, dur)                # no timings or different split -> even split of the shown text
        timeline.append({'i': i, 'scene': si, 'start': t, 'end': t + dur, 'words': [{**w, 't0': w['t0'] + t, 't1': w['t1'] + t} for w in words]})
        chunks.append(a); t += dur
        nxt = beats[i + 1][0] if i + 1 < len(beats) else None
        gap = GAP_SCENE if nxt is not None and nxt != si else GAP_BEAT
        if i == 0 and ep.get('quiz'):
            gap = float(ep['quiz'].get('countdown_s', 4)) + 0.3
            timeline[-1]['countdown'] = [t + 0.15, t + gap - 0.15]
        if nxt is not None:
            chunks.append(np.zeros(int(gap * SR), dtype=np.float32)); t += gap
    tail = np.zeros(int(0.6 * SR), dtype=np.float32)
    audio = np.concatenate(chunks + [tail])
    peak = np.max(np.abs(audio)) or 1
    audio = audio / peak * 0.89
    wav = out_dir / 'voice.wav'; sf.write(wav, audio, SR, subtype='PCM_16')
    return wav, timeline, len(audio) / SR
