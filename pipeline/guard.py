"""Daily guard (own workflow, independent of Publish): is there a video for today and tomorrow (long videos only while
schedule.shorts_auto is false)? If not, tell the owner in
Telegram so they can upload by hand (owner rule 2026-12-24: no day without a video).

python -m pipeline.guard              # check, message only when something is missing
python -m pipeline.guard "some text"  # just send this text
"""
import datetime as dt, sys
from zoneinfo import ZoneInfo
from . import notify
from .common import CFG, ROOT, load

DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']


def problems(now, hist, queue, inbox, sc):
    """-> (lines, queued long episodes that are due today and not uploaded)"""
    tz = ZoneInfo(sc['timezone'])
    day_of = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).astimezone(tz).date()
    requeued = {e.get('replaces') for e in queue} - {None}       # a broken upload waiting for its new version does not count
    out, due = [], []
    auto = sc.get('shorts_auto', True)                           # False: Shorts are the owner's own job, only long videos are checked
    for d, name in ((0, 'امروز'), (1, 'فردا')):
        day = now.astimezone(tz).date() + dt.timedelta(days=d)
        up = [e for e in hist if e.get('video_id') not in requeued and (e.get('publish_at') or e.get('uploaded_at')) and day_of(e.get('publish_at') or e['uploaded_at']) == day]
        longs, shorts = [e for e in up if e['kind'] == 'long'], [e for e in up if e['kind'] == 'short']
        q = [e for e in queue if day_of(e['publish_at']) == day]
        if q and d == 0:
            due += q; out += [f'❌ ویدیوی بلند امروز هنوز آپلود نشده: {e["upload"]["title"]}' for e in q]
        if not longs and not q and DAYS[day.weekday()] in sc['long_days']:
            out.append(f'❌ برای {name} ({day}) ویدیوی بلند نوشته یا آپلود نشده است.')
        if auto and not shorts and d == 0:
            out.append(f'❌ برای {name} ({day}) هیچ شورتی آپلود نشده است.')
        if auto and not up and not q and d == 1:
            out.append(f'⚠️ برای {name} ({day}) هنوز هیچ ویدیویی آماده نیست.')
    if not auto:
        return out, due
    stock = any(i['status'] in ('new', 'wait') and i.get('size', 0) <= 20 * 1024 * 1024 for i in inbox)
    covered = {day_of(e['publish_at']) for e in hist if e['kind'] == 'short' and e.get('publish_at')}
    empty = [d for d in (now.astimezone(tz).date() + dt.timedelta(days=k) for k in (1, 2)) if d not in covered]
    if empty and not stock:
        out.append(f'⚠️ برای {empty[0]} شورتی زمان‌بندی نشده و چیزی هم در کانال تلگرام نمانده؛ ویدیوی جدید بفرست یا خودت آپلود کن.')
    return out, due


def main():
    if len(sys.argv) > 1 and sys.argv[1].strip():
        sys.exit(0 if notify.send(sys.argv[1]) else 1)
    queue = [load(f) for f in sorted((ROOT / 'queue').glob('*.json'))]
    hist = load('data/history.json', {'episodes': []})['episodes']
    try:                                                 # the channel itself knows the owner's manual uploads too
        from . import youtube
        hist = youtube.on_channel(youtube.client())
        for v in sorted(hist, key=lambda v: v['publish_at'])[-16:]:
            print(v['publish_at'], v['kind'], 'scheduled' if v['scheduled'] else 'public', v['video_id'], v['title'][:60])
    except (Exception, SystemExit) as e:
        print('guard: channel not readable, using data/history.json:', type(e).__name__, str(e)[:150])
    lines, due = problems(dt.datetime.now(dt.timezone.utc), hist, queue,
                          load('data/shorts_inbox.json', {'items': []})['items'], CFG['schedule'])
    if not lines:
        print('guard: today and tomorrow are covered'); return
    msg = 'KOUMANDI: خطر روز بدون ویدیو\n\n' + '\n'.join(lines)
    print(msg); ok = notify.send(msg)
    for ep in due:
        u = ep['upload']
        notify.manual(ep['id'], 'ساخت یا آپلود خودکار تا این لحظه انجام نشده', u['title'],
                      u['description'].replace('{CHAPTERS}', '').replace('{LONG_URL}', '').strip() + '\n\n' + ' '.join(u.get('hashtags', [])),
                      u.get('tags', []), 'امروز ساعت ' + CFG['schedule']['long_time_local'] + ' تهران',
                      'فایل آماده‌ای نیست، مگر پیام «آپلود دستی» قبلی لینک داده باشد؛ یک ویدیوی خودت را بگذار')
    sys.exit(0 if ok else 1)                             # not delivered -> red run -> GitHub e-mails the owner


if __name__ == '__main__':
    main()
