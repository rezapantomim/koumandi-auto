"""YouTube Data API v3: scheduled upload, thumbnail, playlist, comment. Free quota (10 000 units/day, an upload costs 1600).

Credentials: env YT_TOKEN_JSON = {"client_id","client_secret","refresh_token","token_uri"} made once by tools/yt_auth.py.
The Google Cloud OAuth app must be in "In production" mode, otherwise the refresh token dies after 7 days.
"""
import datetime as dt, json, os, re, socket, ssl, sys, time
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from .common import CFG

SCOPES = ['https://www.googleapis.com/auth/youtube.upload', 'https://www.googleapis.com/auth/youtube.force-ssl']


def client():
    creds = Credentials.from_authorized_user_info(json.loads(os.environ['YT_TOKEN_JSON']), SCOPES)
    creds.refresh(Request())
    yt = build('youtube', 'v3', credentials=creds, cache_discovery=False)
    me = yt.channels().list(part='snippet', mine=True).execute(num_retries=3)['items'][0]['snippet']
    want = CFG['channel']['handle'].lower()
    if (me.get('customUrl') or '').lower() != want:
        raise SystemExit(f'Token belongs to {me.get("customUrl")} / {me.get("title")}, not {want} -> refusing to upload')
    return yt


def upload(yt, video, ep, title, description, tags):
    publish = dt.datetime.fromisoformat(ep['publish_at'].replace('Z', '+00:00'))
    kids = CFG['channel'].get('made_for_kids')
    if kids is None:
        raise RuntimeError('config/channel.json channel.made_for_kids is not set (true/false) -> refusing to upload')
    status = {'selfDeclaredMadeForKids': bool(kids), 'containsSyntheticMedia': bool(CFG.get('ai_disclosure', True)), 'embeddable': True}
    if publish > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=20):
        status.update(privacyStatus='private', publishAt=ep['publish_at'])
    else:
        status.update(privacyStatus='public')            # we are late -> publish right away
    body = {'snippet': {'title': title[:100], 'description': description[:4900], 'tags': tags, 'categoryId': CFG['channel']['category_id'],
                        'defaultLanguage': CFG['channel']['language'], 'defaultAudioLanguage': CFG['channel']['language']}, 'status': status}
    req = yt.videos().insert(part='snippet,status', body=body, media_body=MediaFileUpload(str(video), chunksize=8 * 1024 * 1024, resumable=True))
    return _send(req)['id']


def _transient(e):
    """Network drops (SSL EOF, reset, timeout) and YouTube 5xx/429 pass; anything else is a real error."""
    from googleapiclient.errors import HttpError
    if isinstance(e, HttpError):
        return e.resp.status in (429, 500, 502, 503, 504)
    return isinstance(e, (ssl.SSLError, ConnectionError, socket.timeout, TimeoutError, OSError))


def _send(req, waits=(10, 30, 60, 120, 240, 300, 300)):
    """Upload a resumable request chunk by chunk; on a network drop wait and resume from the last chunk YouTube has."""
    resp, fails = None, 0
    while resp is None:
        try:
            _, resp = req.next_chunk(num_retries=3)
            fails = 0
        except Exception as e:
            if not _transient(e) or fails >= len(waits):
                raise
            print(f'upload interrupted ({type(e).__name__}: {str(e)[:120]}), resuming in {waits[fails]}s', file=sys.stderr)
            time.sleep(waits[fails]); fails += 1
    return resp


def on_channel(yt):
    """The newest 50 uploads that are public or scheduled, as history-like entries - also what the owner uploaded by hand.
    Private videos without a publish time are left out. Costs 3 quota units."""
    up = yt.channels().list(part='contentDetails', mine=True).execute(num_retries=3)['items'][0]['contentDetails']['relatedPlaylists']['uploads']
    ids = [i['contentDetails']['videoId'] for i in
           yt.playlistItems().list(part='contentDetails', playlistId=up, maxResults=50).execute(num_retries=3)['items']]
    out = []
    for v in yt.videos().list(part='status,snippet,contentDetails', id=','.join(ids)).execute(num_retries=3)['items'] if ids else []:
        st = v['status']
        at = st.get('publishAt') or (v['snippet']['publishedAt'] if st['privacyStatus'] == 'public' else None)
        if not at:
            continue
        m = re.fullmatch(r'P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', v['contentDetails'].get('duration', 'PT0S'))
        d, h, mi, s = (int(x or 0) for x in m.groups()) if m else (0, 0, 0, 0)
        secs = ((d * 24 + h) * 60 + mi) * 60 + s
        out.append({'video_id': v['id'], 'title': v['snippet']['title'], 'publish_at': at, 'seconds': secs,
                    'kind': 'short' if secs <= 180 else 'long', 'scheduled': bool(st.get('publishAt'))})
    return out


def unschedule(yt, vid):
    """Make an earlier (broken) upload private and drop its scheduled publish time. Nothing is deleted."""
    items = yt.videos().list(part='status', id=vid).execute(num_retries=3).get('items') or []
    if not items:
        return False
    st = {k: v for k, v in items[0]['status'].items() if k in ('selfDeclaredMadeForKids', 'containsSyntheticMedia', 'embeddable', 'license', 'publicStatsViewable')}
    def put(privacy):
        yt.videos().update(part='status', body={'id': vid, 'status': {**st, 'privacyStatus': privacy}}).execute(num_retries=3)

    def state():
        for wait in (2, 6):                              # the read can lag behind the update
            time.sleep(wait)
            s = yt.videos().list(part='status', id=vid).execute(num_retries=3)['items'][0]['status']
            if s.get('privacyStatus') == 'private' and not s.get('publishAt'):
                return True
        print('unschedule', vid, 'still', s.get('privacyStatus'), s.get('publishAt'), file=sys.stderr)
        return False

    put('private')
    if state():
        return True
    try:                                                 # YouTube kept the publish time: leaving 'private' for a moment drops it
        put('unlisted')
    finally:
        put('private')
    if not state():
        raise RuntimeError(f'{vid} is still scheduled')
    return True


def set_thumb(yt, vid, jpg):
    try:
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(jpg), mimetype='image/jpeg')).execute(num_retries=3); return True
    except Exception as e:                               # needs a phone-verified channel
        print('thumbnail not set:', e); return False


def playlist_id(yt, title):
    page = None
    while True:
        r = yt.playlists().list(part='snippet', mine=True, maxResults=50, pageToken=page).execute(num_retries=3)
        for p in r['items']:
            if p['snippet']['title'] == title:
                return p['id']
        page = r.get('nextPageToken')
        if not page:
            break
    r = yt.playlists().insert(part='snippet,status', body={'snippet': {'title': title, 'defaultLanguage': CFG['channel']['language']},
                                                           'status': {'privacyStatus': 'public'}}).execute(num_retries=3)
    return r['id']


def add_to_playlist(yt, vid, key):
    title = CFG['channel']['playlists'].get(key)
    if title:
        yt.playlistItems().insert(part='snippet', body={'snippet': {'playlistId': playlist_id(yt, title),
                                                                    'resourceId': {'kind': 'youtube#video', 'videoId': vid}}}).execute(num_retries=3)


def comment(yt, vid, text):
    """Top-level comment from the channel. Only works once the video is public (pinning is not possible through the API)."""
    yt.commentThreads().insert(part='snippet', body={'snippet': {'videoId': vid, 'topLevelComment': {'snippet': {'textOriginal': text}}}}).execute(num_retries=3)


def is_public(yt, vid):
    r = yt.videos().list(part='status', id=vid).execute(num_retries=3)['items']
    return bool(r) and r[0]['status']['privacyStatus'] == 'public'
