# ☕ GSC Content Scout

Scout studies the latest 15 Instagram posts of every brand on our list, one post at a time.
It starts with **@getsmartcaffeine**, so it knows what we post today. For each post it:

1. **downloads** the post: video, cover and carousel slides, plus likes, views and caption
2. **transcribes** the voice in every video (ElevenLabs Scribe)
3. **analyzes** the post with Claude, which sees the cover, every carousel slide, every video from start to finish (a frame every second plus every cut, with the speech lined up to each frame), the transcript and the top comments: hook, beats, on-screen text, format, audio, tone, why it works, and what GSC can borrow
4. writes a **playbook** for each brand, then an **idea board** for GSC

Several posts are studied at once (`SCOUT_WORKERS`, default 4), so a full scan takes about an hour.

Every idea is tied to a **reference video** from another brand that already worked. Ideas
without a valid reference video are thrown out and rewritten.

You can watch all of this live in a colorful local dashboard.

| Tab | What you get |
| --- | --- |
| 🎬 **Scan Theater** | Watch Scout work: the video plays in a phone frame, the transcript types out, the analysis pops in, the brand rings fill up, and confetti fires when a brand is done. After the scan, **Replay** runs the whole thing back like a show (1×/2×/4×). |
| 💡 **Idea Board** | Idea cards with hook, concept, script beats, shot list, caption (one-click copy) and hashtags. Each card has its **reference video** beside it (hover to play, click for the full breakdown). Filter by pillar, format, effort or impact. **Idea Lab** brews 5 more ideas for any brief ("exam season", "Diwali"…), and 🎰 **Surprise me** picks one at random. |
| ☕ **GSC Today** | An audit of what GSC posts now: voice, content mix, strengths, gaps, opportunities, and the latest 15 posts. |
| 🔍 **Brand Explorer** | Each brand's playbook ("🏴‍☠️ Steal this", signature formats, hooks that work, lessons for GSC) and all 15 posts with videos, transcripts and analysis. |
| 🏆 **Leaderboard** | Top posts across all brands, ranked against each brand's own median so small and big brands compare fairly. Also: which formats over-perform, the strongest hooks, and a content-pillar heatmap. |
| ✅ **Coverage** | Proof that every account was covered: posts fetched, videos saved, transcribed and analyzed, for each brand. |

## Put it online for the team

Scout runs as a small website your whole team opens with one link and a shared password.
**Scan now** starts a scan from the page, and the site rescans by itself every 7 days.
Cloud servers can't read Instagram directly, so online Scout fetches posts through
[Apify](https://apify.com)'s Instagram Scraper (pay-per-result; the free tier should cover a weekly scan).

1. **Get the keys**
   - Apify: sign up at apify.com → Settings → API & Integrations → copy the personal API token.
   - ElevenLabs and Anthropic keys as in *Setup* below.
2. **Deploy on Render** (render.com, about $7/month for the Starter plan + disk)
   - New → **Blueprint** → connect GitHub → pick `coachboxfit-cell/gsc` and the branch with this code.
   - Render reads `render.yaml` and asks for `TEAM_PASSWORD`, `APIFY_TOKEN`, `ELEVENLABS_API_KEY` and `ANTHROPIC_API_KEY`.
   - Click **Apply**. A few minutes later you get a link like `https://gsc-content-scout.onrender.com`.
3. **Open the link**, enter any username plus the team password, and share both with your team.
   The first scan starts on its own right after deploy (it takes a few hours); watch it live in the Scan Theater.

Check that Apify works with your account (Render → your service → **Shell**):

```bash
python -m scout check-apify magicmind
```

Settings you can change in Render → Environment: `SCAN_EVERY_DAYS` (0 = only when someone presses
Scan now), `TEAM_PASSWORD`. Data (posts, videos, ideas) lives on the service's disk and survives restarts
and redeploys; if the server restarts mid-scan, the scan resumes on its own.

## Setup (once)

You need Python 3.10+ and [ffmpeg](https://ffmpeg.org/download.html) (`brew install ffmpeg` on a Mac).

```bash
pip install -r requirements.txt
```

```bash
cp .env.example .env
```

Fill in `.env`:

- `ANTHROPIC_API_KEY`: from console.anthropic.com
- `ELEVENLABS_API_KEY`: from elevenlabs.io → Profile → API keys
- `IG_USERNAME`: an Instagram account to browse with (see below)

### Instagram login

Instagram blocks anonymous visitors after a handful of requests, so Scout browses with a real
login. **Use a spare Instagram account, not the brand account.** Heavy browsing can trigger
Instagram's "suspicious activity" checks. Log in once:

```bash
instaloader --login YOUR_SPARE_USERNAME
```

This saves a session file; then set `IG_USERNAME=YOUR_SPARE_USERNAME` in `.env`. Alternatively,
copy the `sessionid` cookie from a browser where that account is logged in into `IG_SESSIONID`.

Run Scout from your own computer. Instagram is far more tolerant of a home connection than of a
cloud server.

## Run it

```bash
python -m scout run
```

The dashboard opens at http://127.0.0.1:8765 and fills up live. Scout pauses briefly between
brands so Instagram stays happy, so a full run (17 accounts × 15 posts) takes a while. Grab a coffee ☕.

Other commands:

```bash
python -m scout status                          # coverage table: did we get every account?
python -m scout run --only magicmind neutonic   # retry or refresh specific brands
python -m scout ideas --n 25                    # rewrite the idea board
python -m scout ideas --brief "exam season" --n 5
python -m scout serve                           # just open the dashboard
```

Re-running is cheap: finished downloads, transcripts and analyses are cached in `data/` and
skipped. Only new posts get processed. If an account fails (rate limit, renamed, private), the
run continues, the account shows up red in **Coverage**, and Scout prints the exact retry command.

## Make it yours

- **Brand context**: fill in `brand_notes.md` (product, audience, tone, no-go topics). Claude
  reads it for every post and every idea.
- **Accounts**: add or remove brands in `scout/accounts.py` (handle, name, group, colour).
- **Model**: Claude Opus 5.5 by default (`SCOUT_MODEL` in `.env` to change).

## Rough cost per full run

About 255 posts, roughly 150 of them videos. Claude watches every video in full (a frame
every second plus every cut, with the speech lined up), so analysis is the biggest cost:
about $30–45 per full scan. ElevenLabs: about 1–2 hours of audio, which is within most plans.
Re-runs only pay for new posts. To trade detail for cost, set `SCOUT_WATCH_FPS=0.5`
(a frame every 2 seconds).

## How it's built

```
scout/
  accounts.py     the brands to study
  fetch.py        Instagram via Instaloader: profile, latest 15 posts, media download
  transcribe.py   ElevenLabs speech-to-text (audio extracted with ffmpeg first)
  analyze.py      Claude: per-post breakdown, brand playbooks, ideas (+ reference validation)
  prompts.py      prompts + JSON schemas
  pipeline.py     runs it all, account by account, post by post, writing live progress
  report.py       builds data/report.json for the dashboard
  server.py       local web server (video seeking, live progress API, Idea Lab API)
dashboard/        index.html + app.js + styles.css (no build step)
tests/            end-to-end test with Instagram/ElevenLabs/Claude stubbed
```

Tests: `python -m pytest -q tests`
