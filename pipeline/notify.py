"""Telegram messages to the owner (free). Goes to TELEGRAM_CHAT_ID (private chat with the bot) or, while that is not set, to
the private inbox channel TELEGRAM_SOURCE_CHAT. Owner rule 2026-12-24: every build/upload problem must reach the owner, who
then uploads by hand - no day without a video."""
import os, sys, requests

MARK = '🔔'                                              # shorts.poll ignores texts that start with this


def send(text):
    """True when Telegram accepted every part."""
    tok = os.environ.get('TELEGRAM_BOT_TOKEN')
    chat = os.environ.get('TELEGRAM_CHAT_ID') or os.environ.get('TELEGRAM_SOURCE_CHAT')
    if not tok or not chat:
        print('telegram: no token or chat -> message NOT sent', file=sys.stderr); return False
    if not chat.lstrip('-').isdigit() and not chat.startswith('@'):
        chat = '@' + chat
    text, ok = f'{MARK} {text}', True
    for k in range(0, len(text), 3900):
        part = text[k:k + 3900]
        try:
            r = requests.post(f'https://api.telegram.org/bot{tok}/sendMessage', timeout=20,
                              data={'chat_id': chat, 'text': part if k == 0 else f'{MARK} {part}', 'disable_web_page_preview': 'true'})
            if r.status_code != 200:
                ok = False; print('telegram failed:', r.status_code, r.text[:200], file=sys.stderr)
        except Exception as e:                           # the exception text may hold the URL with the token
            ok = False; print('telegram failed:', type(e).__name__, file=sys.stderr)
    return ok


def reason(err):
    s = str(err)
    if 'uploadLimitExceeded' in s:
        return 'سقف آپلود روزانه‌ی کانال یوتیوب پر شده است'
    if 'quotaExceeded' in s or 'rateLimitExceeded' in s:
        return 'سهمیه‌ی API یوتیوب تمام شده است'
    return s[:300]


def manual(ident, why, title, desc, tags, when, video):
    """Everything the owner needs to upload one video by hand. `video` = where the file is."""
    send(f'آپلود دستی لازم است: {ident}\n\nدلیل: {why}\nزمان انتشار: {when}\nفایل ویدیو: {video}\n\n'
         f'عنوان و کپشن در پیام‌های بعدی است.\n'
         'بعد از آپلود حتماً به Claude خبر بده تا از صف برداشته شود؛ وگرنه ممکن است دوباره خودکار آپلود شود.')
    send(f'عنوان:\n{title}'); send(f'کپشن:\n{desc}'); send('تگ‌ها:\n' + ', '.join(tags))


if __name__ == '__main__':
    sys.exit(0 if send(sys.stdin.read() if len(sys.argv) < 2 else ' '.join(sys.argv[1:])) else 1)
