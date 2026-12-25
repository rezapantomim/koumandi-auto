"""Gemini TTS (Persian) + Gemini pronunciation check.

speak(text, wav_path, voice=None) -> seconds        (24 kHz mono PCM from the API, written as WAV)
check(wav_path, expected_text)    -> {"ok": bool, "issues": [{"word", "heard", "note"}]}
Key: env GEMINI_API_KEY (or .env).
"""
import base64, json, os, pathlib, sys, time
import numpy as np, requests, soundfile as sf

API = 'https://generativelanguage.googleapis.com/v1beta/models'


class QuotaError(RuntimeError):
    pass


def _key():
    k = os.environ.get('GEMINI_API_KEY')
    if not k:
        f = pathlib.Path(__file__).resolve().parent.parent / '.env'
        if f.exists():
            for line in f.read_text(encoding='utf8').splitlines():
                if line.strip().startswith('GEMINI_API_KEY='):
                    k = line.split('=', 1)[1].strip().strip('"').strip("'")
    if not k:
        raise RuntimeError('GEMINI_API_KEY is not set')
    return k


def _cfg():
    from .common import CFG
    return CFG['voice'].get('gemini', {})


def _post(model, body, tries=4):
    for i in range(tries):
        r = requests.post(f'{API}/{model}:generateContent', headers={'x-goog-api-key': _key()}, json=body, timeout=300)
        if r.status_code == 429 and 'PerDay' in r.text:
            raise QuotaError(f'Gemini {model}: daily free quota used up')
        if r.status_code in (429, 500, 503) and i < tries - 1:
            wait = 20 * (i + 1); print(f'gemini {r.status_code}, retry in {wait}s', file=sys.stderr); time.sleep(wait); continue
        if r.status_code >= 400:
            raise RuntimeError(f'Gemini {model} {r.status_code}: {r.text[:400]}')
        return r.json()


LAST_MODEL = None        # the TTS model that voiced the latest speak() call


def speak(text, wav, voice=None, model=None, style=None, avoid=()):
    """Voice `text` into `wav`. Models in `avoid` (they invented speech for this text) are only used when no other is left."""
    global LAST_MODEL
    g = _cfg()
    model = model or g.get('model', 'gemini-3.8-flash-tts')
    voice = voice or g.get('voice', 'Charon')
    style = style if style is not None else g.get('style', '')
    lead = (style + '\n') if style else ''
    prompt = (f'{lead}Speak ONLY the Persian transcript below, word for word. Never read these directions aloud and never speak English. '
              'Your very first spoken word is the first word of the transcript and your last is its last word: no greeting, '
              'no introduction, no warm-up story, no comment and no sentence of your own anywhere.\n\n'
              f'Transcript:\n{text}')
    body = {'contents': [{'parts': [{'text': prompt}]}],
            'generationConfig': {'responseModalities': ['AUDIO'],
                                 'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': voice}}}}}
    models = [model] if model != g.get('model', 'gemini-3.8-flash-tts') else [model] + g.get('fallback_models', [])
    models = sorted(models, key=lambda m: m in avoid)      # stable: the usual order, avoided ones last
    part, why = None, []
    if len(models) == 1:
        models = models * 3                            # SAFETY refusals are random: the same text often passes the next time
    for k, m in enumerate(models):                     # each TTS model has its own free daily quota and its own filter
        try:
            j = _post(m, body)
        except QuotaError:
            why.append(f'{m}: daily quota'); print(f'{m}: daily quota used', file=sys.stderr)
            if len(set(models)) == 1:
                break
            continue
        c = (j.get('candidates') or [{}])[0]
        parts = (c.get('content') or {}).get('parts') or []
        if parts and 'inlineData' in parts[0]:
            part = parts[0]['inlineData']; LAST_MODEL = m; break
        why.append(f'{m}: no audio ({c.get("finishReason")})')   # e.g. SAFETY false positive -> next model
        print(why[-1], file=sys.stderr)
    if part is None and why[-1].endswith('daily quota') and len(set(models)) == 1:
        raise QuotaError(f'Gemini TTS {models[0]}: daily free quota used up')
    if part is None:
        raise RuntimeError('Gemini TTS failed on every model: ' + '; '.join(why))
    pcm = np.frombuffer(base64.b64decode(part['data']), dtype='<i2')
    rate = int(part.get('mimeType', 'rate=24000').split('rate=')[-1].split(';')[0]) if 'rate=' in part.get('mimeType', '') else 24000
    sf.write(str(wav), pcm, rate, subtype='PCM_16')
    return len(pcm) / rate


CHECK_PROMPT = """You are a strict native Persian (Farsi) speech reviewer. Listen to the audio and compare it with the script below.
The script may carry diacritics (اعراب) that show the intended reading of ambiguous words.
Do NOT report a word read in its formal form instead of the colloquial spelling or the reverse (یه/یک، نشون/نشان، کوچیک/کوچک، می‌کنن/می‌کنند): that is style, not a mistake.
List every word the speaker pronounced wrongly: wrong vowel (e.g. kerm vs karam), a homograph read with the wrong meaning,
a missing or wrong ezafe, a skipped/added word, or a clearly non-standard (non-Tehrani) reading. Ignore small differences in
speed, emotion or pauses. If the audio contains ANY speech that is not in the script (English, the reading directions, a sentence said twice, a translation), report it as an issue with word "(extra speech)" and heard = what was said. Answer only JSON: {"ok": true|false, "issues": [{"word": "<script word>", "heard": "<what you heard, in Persian letters with diacritics>", "note": "<short reason>"}]}

Script:
"""


def _check_result(data):
    """The check models sometimes answer with the bare issue list, or wrap the object in a list: bring every shape to
    {"ok", "issues"}. Anything else raises, so the caller asks the next model (never a silent pass)."""
    if isinstance(data, list):
        if len(data) == 1 and isinstance(data[0], dict) and ('issues' in data[0] or 'ok' in data[0]):
            data = data[0]
        else:
            data = {'ok': not data, 'issues': data}
    if not isinstance(data, dict) or not ('issues' in data or 'ok' in data):
        raise ValueError(f'unexpected check answer: {str(data)[:100]}')
    issues = data.get('issues') or []
    if not isinstance(issues, list) or not all(isinstance(x, dict) and 'word' in x for x in issues):
        raise ValueError(f'unexpected check issues: {str(issues)[:100]}')
    return {**data, 'issues': issues}


def check(wav, expected, model=None):
    model = model or _cfg().get('check_model', 'gemini-3.8-flash')
    data = base64.b64encode(pathlib.Path(wav).read_bytes()).decode()
    body = {'contents': [{'parts': [{'inlineData': {'mimeType': 'audio/wav', 'data': data}}, {'text': CHECK_PROMPT + expected}]}],
            'generationConfig': {'responseMimeType': 'application/json', 'temperature': 0}}
    j = _post(model, body)
    txt = j['candidates'][0]['content']['parts'][0]['text']
    return _check_result(json.loads(txt))


TIMES_PROMPT = """Listen to this Persian speech. It reads the numbered lines below, in order, one after another.
For every line give the time in seconds (decimals, from the start of the audio) at which the speaker begins its FIRST word.
Answer only JSON: {"starts": [<line 1 start>, <line 2 start>, ...]} with exactly one number per line.

Lines:
"""


def line_starts(wav, lines, model=None):
    """Ask the check model when each script line starts in the audio (used to cut a chunk into beats)."""
    model = model or _cfg().get('check_model', 'gemini-3.8-flash')
    data = base64.b64encode(pathlib.Path(wav).read_bytes()).decode()
    numbered = '\n'.join(f'{i + 1}. {t}' for i, t in enumerate(lines))
    body = {'contents': [{'parts': [{'inlineData': {'mimeType': 'audio/wav', 'data': data}}, {'text': TIMES_PROMPT + numbered}]}],
            'generationConfig': {'responseMimeType': 'application/json', 'temperature': 0}}
    j = _post(model, body)
    data = json.loads(j['candidates'][0]['content']['parts'][0]['text'])
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0]
    return [float(x) for x in (data if isinstance(data, list) else data['starts'])]
