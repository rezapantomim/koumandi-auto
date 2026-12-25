# Project state — 2026-11-27

## Done
- Project created from rezfitlab-auto (same mix: writer on the owner's PC via Claude Code + Task Scheduler, render/upload on
  GitHub Actions). Not committed / no GitHub repo yet.
- Channel: KOUMANDI, @koumandiapp (app = educational adventure game, characters کوروش، میا، ایمان). Instagram link set.
- Shorts: `pipeline/shorts.py` — Telegram channel posts (bot admin) → inbox → YouTube Shorts (caption → title/desc/hashtags,
  optional cover photo in the same album). Caption parsing tested.
- Long: Persian rules/critic/skill (`koumandi-writer`), schema (layers hook/story/fact/game/summary/cta, `short_clip` visual,
  `pronunciation_checked`), validator (diacritics only in `say`, same words as `text`), planner (every 2 days from 2026-11-28, 19:00 Tehran).
- Voice: edge-tts rejected by the owner; ElevenLabs code kept (engine "elevenlabs") but no budget. Active: Gemini TTS
  (`pipeline/gemini_tts.py`, gemini-3.8-flash-tts, voice Puck, free AI Studio key in .env / secret GEMINI_API_KEY).
  Gemini misreads homographs without diacritics; with diacritics OK. Every episode is listened back by gemini-3.5-flash
  (blocks of 12 beats), wrong beats re-voiced twice, then the episode fails. Test video OK. Free-tier 429s seen (retry works);
  daily request cap for ~80 beats/video unknown until the first real long video.
- Renderer: Vazirmatn, RTL, Persian labels, new RTL thumbnail. Local test render OK (tests/L-20261128-test-silkworm.json).

## Decisions
- Shorts source = Telegram (Instagram needs Business account + Meta app). Long = narrated educational, topics from Shorts.
- made_for_kids = false (general audience), owner decision 2026-11-27.

## Live (2026-11-27)
- Google Cloud project `koumandi-youtube` (separate from the app's own `koumandi` project, which holds the app's Supabase
  Google sign-in - do not touch its OAuth): YouTube Data API v3, OAuth app "KOUMANDI Uploader" In production, Desktop client
  `koumandi-uploader`; home/privacy on GitHub Pages (main /docs). Token verified for @koumandiapp.
- Repo github.com/rezapantomim/koumandi-auto (public). Secrets: TELEGRAM_BOT_TOKEN, TELEGRAM_SOURCE_CHAT (-1004409679328, private
  inbox channel KOUMANDI.APP, bot @KOUMANDIBOT admin), GEMINI_API_KEY, PIXABAY_API_KEY, YT_TOKEN_JSON. TELEGRAM_CHAT_ID not set
  (owner never pressed Start) -> no Telegram reports yet.
- First Shorts published by Actions: TG-144 youtu.be/rb_qw_wn4wQ, TG-115 youtu.be/dznWn9pqHjg (public, covers set).
- Inbox: owner posts cover + caption + video in any order; 10 videos > 20 MB marked too_big (owner re-sends compressed).

## Long videos (2026-11-27)
- Schedule: Short daily 17:00 Tehran (YouTube publishAt), long Sat/Mon/Wed/Fri 19:00. Writer: Task Scheduler 'KOUMANDI Writer'
  daily 09:00 (needs .claude/settings.json copied from docs/claude-settings.example.json by the owner).
- Gemini free tier = 10 TTS requests/day PER MODEL -> voicing in 2-3 chunks (~260 words), split at pauses (DP), per-chunk check
  (gemini-3.5-flash), model chain 3.8-flash-tts -> 3.1-flash-tts-preview -> 3.8-flash-lite-tts on quota or SAFETY
  (3.1-preview falsely blocked a harmless chunk). YouTube API quota resets 08:00 UTC; daily cap 5 uploads, longs before Shorts.
- First long L-20261128-deep-sea-lights (not_before 08:10Z) -> built by the 12:43Z run on 28 Nov, publish 19:00. Local preview OK (6:08).

## Next
- Long videos: queue empty. Register the writer (`scripts/install-schedule.ps1`) and do a first writer run; first slot 2026-11-28 19:00 Tehran.
- Verify the first scheduled (cron) run of Publish.

## Open issues
- Custom thumbnails need a phone-verified channel; for Shorts the API thumbnail does not show in the Shorts feed.
- Telegram Bot API downloads only files ≤ 20 MB.
- tools/stock_search.py, image_search.py and Diagrams.tsx still carry rezfitlab defaults (Turkish diagram labels) — diagrams
  are not in the KOUMANDI visual list; stock/image tools are language-neutral.
- 2026-11-27 owner rules for long videos: no own Shorts (short_clip banned), >=50% image/collage, >=1/3 collage, text cards <=15%,
  conversational Tehrani tone, `rehook` beat every <=220 words, diacritics on special words. Enforced in tools/validate.py.
  L-20261128 rewritten under these rules (775 words, 57 beats, critic 8.6).
- 2026-11-27 owner loved the L-20261128 visuals/edit (keep this style); disliked edge voice. Puck style prompt now conversational.
  Actions test build (voice_engine=edge) OK 5:18. Local renders: Remotion headless shell exe vanished (antivirus?) -> set REMOTION_BROWSER to installed chrome.exe.
- Decision 2026-11-28: keep 4 longs/week (SAT/MON/WED/FRI) + 1 Short/day until Fri 2026-12-04; then review feedback/retention and decide on a daily long (change = schedule.long_days in config/channel.json).
- 2026-12-03: Mon/Wed longs were missed (writer: no permissions, then CLI OAuth expired). Written manually and queued: L-20261203 sky (Thu 19:00), L-20261206 Venus (Sun 19:00). Owner must re-login the claude CLI for the 09:00 writer.

## 2026-12-03 Thursday long missed
- The build failed: Gemini check models gave 503 for about an hour, and then the daily free quota ran out.
- The queue moves one day: blue-sky goes out Fri 4 Dec, Antikythera Sat 5 Dec, Venus stays Sun 6 Dec. `not_before` limits builds to one per day.
- Mon 7 Dec is unwritten. The writer needs the owner to log in to the claude CLI again.
- tts.py no longer waits and retries when the only errors are daily-quota errors.
- 2026-12-04: Antikythera failed three times. Run 1: Antikythera mispronounced. Run 2: colloquial/formal swaps. Run 3: the daily TTS quota ran out, because every run re-voices every chunk. It moves to Sat 5 Dec; Venus stays Sun 6 Dec. Builds start after the 08:00Z quota reset. The checker now ignores register swaps and keeps the best take of each chunk.

- 2026-12-08: The owner decided to keep 4 longs a week (Sat/Mon/Wed/Fri) plus 1 Short a day. No daily long.

- 2026-12-24 OWNER RULE: no day without a video. Any build/upload problem or upload limit -> alert the owner at once (Telegram) with title, caption, tags and file; the owner uploads by hand. After a manual upload remove the item from queue/ (else it is uploaded twice). Code: pipeline/notify.py, pipeline/guard.py, workflow Guard (twice a day).
- 2026-12-23: TTS model order is now 3.1-flash-tts-preview first (3.8-flash-tts adds unscripted speech); line timing must confirm every voice chunk, otherwise no upload.

## Voice of the long videos (owner OK, 2026-12-25)
- Only `gemini-3.1-flash-tts-preview` (10 requests/day). SAFETY refusal -> same model again, max 3. Quota used up -> build waits
  (⏳, no alert) and alerts the owner only when < 30 h are left. Approved chunks are cached at once. Builds start 72 h ahead.
- «کومندی» only in `voice.fixed_line` (config/channel.json), one beat of its own; validator enforces it. Its recording would be
  `assets/voice/brand_line.wav` (none yet: the owner rejected the takes cut from the hammer and blind-spot videos, 2026-12-25; until then voiced normally).
- `Voice lab` workflow (by hand, no quota): cuts the brand sentence from approved takes, tests Whisper on Persian.
- 2026-12-25: owner chose ElevenLabs voice Meisam (`voice.elevenlabs`, model eleven_v4) for long videos; `engine` is elevenlabs.
  Gemini still listens back (words + line timing). Needs GitHub secret ELEVENLABS_API_KEY; until then only episodes due in < 30 h
  are built (Gemini voice), the others wait. Sample cost 206 credits for 413 characters; plan Creator, 122k credits/month.
- 2026-12-25: owner: hammer stays as it is, mantis is voiced by Meisam; the remakes chameleon v2 and tardigrade v2 keep the old Gemini voice (`"voice": {"engine": "gemini"}`
  in the episode file). Meisam from the flamingo video (28 Dec) on, for every new video.
- First Meisam video: mantis (Wp28xBLi3Qc), 7 takes = 4,531 credits; the API charges ~0.44 credits/character, a clean episode ~2,000.
  The free Gemini check quota is the bottleneck now (3 paid takes were repeated only because the timing check was out of quota; fixed).
- 2026-12-25: the owner uploads, schedules and publishes ALL Shorts by hand. `schedule.shorts_auto` = false: Publish no longer reads
  the Telegram inbox or uploads Shorts, Guard checks long videos only. `pipeline/shorts.py` stays, unused (true turns it on again).
- 2026-12-25: new thumbnail style (docs/THUMBNAILS.md) set on all 13 long videos; old pictures in `work/thumbs-backup-2026-12-25` (owner's PC).
