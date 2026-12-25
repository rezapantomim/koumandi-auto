"""Thumbnail of a long video: one huge subject + one short headline (docs/THUMBNAILS.md).

prepare(ep) -> the `thumb` props for render/src/Thumb.tsx; pictures are named by their id in the episode's own visuals.
python -m pipeline.thumb <episode id> [...]            # only build the thumbnails -> work/thumbs/<id>.jpg
python -m pipeline.thumb --sheet <episode id> [...]    # contact sheet of the episode's pictures (to choose the subject)
python -m pipeline.thumb --apply <episode id> [...]    # build and set on the uploaded YouTube video
"""
import io, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageDraw
from .common import CFG, PUBLIC, ROOT, WORK, load, save


def pictures(ep):
    return {str(p['id']): p for s in ep['scenes'] for b in s['beats'] for p in b['visual'].get('images', [])}


def prepare(ep):
    t = ep.get('thumb')
    if not t:
        return None
    from .media import _picture
    out = PUBLIC / 'img'; out.mkdir(parents=True, exist_ok=True)
    pics, heroes = pictures(ep), []
    for k, h in enumerate(t['heroes']):
        im = Image.open(io.BytesIO(_picture(pics[str(h['id'])]))).convert('RGB'); im.thumbnail((2400, 2400))
        name = f'{ep["id"]}_thumb_{k}.jpg'; im.save(out / name, quality=93)
        heroes.append({'src': f'img/{name}', 'x': h.get('x', 50), 'y': h.get('y', 50), 'zoom': h.get('zoom', 1.05), 'flip': h.get('flip', False)})
    return {'heroes': heroes, 'arrow': t.get('arrow'), 'text': t.get('text', 'top')}


def find(ep_id):
    return load(next(f for d in ('queue', 'archive') for f in (ROOT / d).glob(f'{ep_id}.json')))


def build(ep):
    from .run import remotion
    out = WORK / 'thumbs'; out.mkdir(parents=True, exist_ok=True)
    props = {'id': ep['id'], 'kind': 'long', 'fps': 30, 'width': 1280, 'height': 720, 'durationInFrames': 30, 'style': CFG['style'],
             'handle': CFG['channel']['handle'], 'scenes': [], 'beats': [], 'quiz': None, 'thumbText': ep['thumb_text'],
             'thumbHighlight': ep.get('thumb_highlight', ''), 'thumbClip': None, 'thumbImg': None, 'thumb': prepare(ep)}
    pf = out / f'{ep["id"]}.props.json'; save(pf, props); jpg = out / f'{ep["id"]}.jpg'
    remotion('still', 'src/index.ts', 'Thumb', str(jpg), f'--props={pf}', '--image-format=jpeg', '--jpeg-quality=92', '--log=error')
    return jpg


def sheet(ep):
    from .media import _picture
    pics = list(pictures(ep).values()); W = Image.new('RGB', (5 * 300, ((len(pics) + 4) // 5) * 222)); d = ImageDraw.Draw(W)
    def small(p):
        try:
            im = Image.open(io.BytesIO(_picture(p))).convert('RGB'); im.thumbnail((296, 200)); return im
        except Exception as e:
            print('no picture', p['id'], str(e)[:80])
    with ThreadPoolExecutor(5) as pool:
        ims = list(pool.map(small, pics))
    for k, p in enumerate(pics):
        x, y = (k % 5) * 300, (k // 5) * 222; d.text((x + 4, y + 204), str(p['id'])[:44], fill='white')
        if ims[k]:
            W.paste(ims[k], (x, y))
    out = WORK / 'thumbs'; out.mkdir(parents=True, exist_ok=True); W.save(out / f'{ep["id"]}.sheet.jpg', quality=80)


def main(a):
    flags, ids = {x for x in a if x.startswith('--')}, [x for x in a if not x.startswith('--')]
    bad = 0
    for i in ids:
        ep = find(i)
        if '--sheet' in flags:
            sheet(ep); continue
        jpg = build(ep); print('thumbnail', jpg)
        if '--apply' in flags:
            from . import youtube
            vid = next(e['video_id'] for e in reversed(load('data/history.json', {'episodes': []})['episodes']) if e['id'] == i)
            yt = youtube.client()
            sn = (yt.videos().list(part='snippet', id=vid).execute(num_retries=3).get('items') or [{}])[0].get('snippet', {})
            old = max(sn.get('thumbnails', {}).values(), key=lambda t: t.get('width', 0), default=None)
            try:                                         # keep the replaced picture (the owner's own ones too)
                (jpg.parent / f'{i}.old.jpg').write_bytes(urllib.request.urlopen(old['url'], timeout=30).read())
            except Exception as e:
                print('old thumbnail not saved:', i, str(e)[:100])
            ok = youtube.set_thumb(yt, vid, jpg); print('set on', vid, i, ok)
            bad += not ok
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main(sys.argv[1:])
