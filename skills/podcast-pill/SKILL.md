---
name: podcast-pill
description: "Generates the 'Podcast Pill: The Divide' — a short 2-voice debate on the lead story using Grok TTS voices. Runs after editor, before render."
---

# Podcast Pill — The Divide

## When to use
After the editor has written `edition.json` to `/tmp/v2/edition.json`. The lead story is already selected.

## What it does
1. Reads `/tmp/v2/edition.json` → extracts the lead story (kicker, title, summary)
2. Generates a **natural dialogue** between two characters:
   - **Castor** — the realist: pragmatic, grounded, skeptical of hype
   - **Luna** — the contrarian: optimistic, provocative, sees opportunity
3. The dialogue is ~4-5 exchanges (60-90 seconds total), each line 1-3 sentences
4. Calls `text_to_speech` for each voice (provider: xai), saves to temp files
5. Concatenates both audio files into one `.ogg` using `ffmpeg` via terminal
6. Copies the final `.ogg` to `/tmp/v2/podcasts/lead_<date_iso>.ogg`
7. Writes podcast metadata to `/tmp/v2/podcast_meta.json`:
   ```json
   {
     "ogg_rel_path": "podcasts/lead_<date_iso>.ogg",
     "duration_sec": 55,
     "date_iso": "<date_iso>",
     "issue_no": <from edition.json>,
     "model": "xai/grok-tts-v1"
   }
   ```

## Characters

### Castor (realist)
- Voice: `castor` (xAI)
- Tone: Measured, slightly dry, fact-based. "The data says..."
- Always brings it back to reality: market impact, timelines, engineering challenges

### Luna (contrarian)
- Voice: `luna` (xAI)
- Tone: Warm, slightly playful, big-picture. "But what if..."
- Always finds the silver lining, the alternative angle, the long game

## Dialogue structure (template)

The dialogue MUST be a true back-and-forth, NOT two monologues. Each line is
generated as a separate TTS clip, then concatenated in alternation.

**Duration target: 50-75 seconds, not longer.** If the dialogue is over 75s, trim.
If shorter, add more exchanges or make each line 2-3 sentences.

```
Castor: [Facts the story — the concrete event, the delay/launch/problem]
Luna:   [Reframes it — sees the opportunity, the upside, the alternative]
Castor: [Pushes back — the risks, the downsides, the uncertainty]
Luna:   [Counters — broader trend, historical pattern, competitive angle]
Castor: [Concedes some ground but stays grounded]
Luna:   [Closes on a provocative or forward-looking note]
```

Natural language, not robotic. Each line should sound like a person talking, not
reading a script. Use contractions, occasional pauses, rhetorical questions.
Each exchange references what the other just said — "you say that, but...",
"maybe, but look at it this way..." — so it feels like a real conversation.

## Audio generation — line-by-line alternation (CRITICAL)

DO NOT generate one long Castor block then one long Luna block.
Generate each exchange AS A SEPARATE TTS CALL, alternating voices:

1. Set TTS provider to xai, voice castor → generate line 1 → save as temp1.ogg
2. Set TTS provider to xai, voice luna → generate line 2 → save as temp2.ogg
3. Set TTS provider to xai, voice castor → generate line 3 → save as temp3.ogg
4. Set TTS provider to xai, voice luna → generate line 4 → save as temp4.ogg
5. Set TTS provider to xai, voice castor → generate line 5 → save as temp5.ogg
6. Set TTS provider to xai, voice luna → generate line 6 → save as temp6.ogg

Then concat ALL temp files IN ORDER with ffmpeg to produce the final audio.
This creates the natural conversation rhythm: Castor says something, Luna
responds, Castor pushes back, Luna counters — each in their own voice.

## Critical rules

- **Read `issue_no` from edition.json** — never hardcode it. Use `read_file` to
  get `/tmp/v2/edition.json` and parse `data["issue_no"]` for the metadata.
- **Provider is `xai`** — set once in config (`hermes config set tts.provider xai --profile luke`),
  and run.sh step 7 grants the `tts` toolset so `text_to_speech` is actually callable. **Never
  switch to ElevenLabs**: the voices are xAI (see pitfall 3).
- Per-line voice switching (the tool takes no voice parameter):
  `hermes config set tts.xai.voice_id castor --profile luke` → generate → same for `luna`.
  Both are real xAI voices; `castor` and `luna` are custom clones (an invalid id 404s).
- Generate 6 clips in alternating order, then concat with ffmpeg
- **Duration target: 50-75 seconds.** If longer than 75s, reduce dialogue lines.
- **Save ffmpeg output** to `/tmp/v2/podcasts/lead_<date_iso>.ogg`
- **Create dir** `/tmp/v2/podcasts/` before writing
- **Leave the provider on `xai`** — do not restore `edge`; the pill is the main TTS consumer here.
- **Write metadata** to `/tmp/v2/podcast_meta.json` with `ogg_rel_path` relative to deploy dir root (e.g. `"podcasts/lead_2026-07-08.ogg"`)
- **Duration from ffprobe:** after concat, get actual duration with:
  ```bash
  ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 /tmp/v2/podcasts/lead_<date_iso>.ogg | cut -d. -f1
  ```

## 🔴 Pitfalls (from production failures)

### 1. DO NOT call TTS via Python imports — USE THE TOOL DIRECTLY
**What went wrong (2026-07-08):** The agent wrote a Python script that imported
`from tools.tts_tool import text_to_speech_tool` from Hermes internals. This
DOES NOT WORK inside `hermes chat -q` — the Python environment is isolated.

**Correct approach:** Call the `text_to_speech` tool DIRECTLY for each dialogue
line. The tool is available in the Hermes toolset alongside `terminal`,
`write_file`, `read_file`. Then use `terminal` to `cp` the output file to the
correct `/tmp/v2/podcasts/` path.

Do NOT write a Python sub-script to orchestrate TTS — orchestrate with the native tools.
### 2. Stay well inside the timeout — don't rely on it to save you
**Fixed 2026-07-28** — `run.sh` step 7 now wraps this call in
`timeout "$MEDIA_TIMEOUT_SECS"` (15 min), same as image-gen, so a genuinely
hung call no longer blocks the rest of the pipeline forever. But 15 minutes
is still the whole run stalling on one non-fatal step — the credit-exhaustion
check right after this call greps the log for the *previous* attempt, so a
slow-but-not-hung run still costs real wall clock before anything downstream
proceeds.

Be fast and decisive anyway. Each TTS call should take ~3-5 seconds. If a
call takes longer, move on and skip that line rather than waiting. 30 seconds
total is the budget for the whole dialogue generation. If you cannot complete
in 30 seconds, write what you have and move on.

If the pipeline is stuck past the 15-minute ceiling (podcast log shows only
"[step 7] podcast pill..." for 15+ min with no timeout message yet), the
timeout will kill it on its own — no manual intervention needed. If it's
stuck for longer than that with no progress in the log at all:
- Kill the hanging `run.sh` process
- Complete deploy manually — see `references/podcast-pill-production-fixes.md`

### 3. Voices are xAI — use the tool, never substitute another provider

**Root cause, fixed 2026-12-05:** the agent could not call `text_to_speech` because run.sh launched
it with `-t file,terminal`, a toolset list that does not include `tts`. The agent then spent its
turn arguing with itself about whether the tool existed and produced **zero clips** (observed
10-23/10-28); the workaround at the time was the ElevenLabs HTTP API, which is why this section
used to document it. run.sh now passes `-t file,terminal,tts`, so **the tool is available — use it,
with `provider: xai`.**

- **ElevenLabs is not a fallback:** that key is at 91 credits and a six-line pill needs ~500, so it
  ships empty audio. edge-tts is broken on this box (403 handshake, expired TrustedClientToken).
- **Voices:** `castor` (Castor) and `luna` (Luna), switched with
  `hermes config set tts.xai.voice_id <name> --profile luke`. Verified 2026-12-05 that the two are
  genuinely distinct: the same sentence rendered 3 s / 22784 B as castor and 4 s / 23962 B as luna.
  They are custom clones — xAI's five built-in voices are eve, ara, rex, sal, leo.
- **An invalid voice id 404s** (`https://api.x.ai/v1/tts`), so a silent fallback to a default voice
  would not go unnoticed. If both characters ever sound the same, check the voice ids first.
- **The xAI call returns `.ogg`/Opus directly** — no mp3 → wav → ogg transcode step, just concat.
- **If the tool is genuinely missing, stop and report it in the log.** Never substitute a different
  provider: that changes the voices the edition ships with and hides the failure.

**A missing pill is silent:** verify with `grep -c 'class="podcast-pill"' index.html` on the
rendered page (0 = no player) plus a live `curl` on the ogg URL.

### 4. Issue counter from edition.json, not assumption
The metadata `issue_no` MUST come from `data["issue_no"]` in the current
`/tmp/v2/edition.json`. On 2026-07-08 the agent wrote `issue_no: 11` instead of
12 because it was hardcoded in the script, not read from the file.

### 4. Duration overshoot — cap at 75s
On 2026-07-08 the generated dialogue was 119 seconds — almost double the target.
If the dialogue text would produce >75s of audio, reduce exchanges from 6 to 4
or trim each line to 1 sentence. The pill is a teaser, not a full podcast.

## Injection (post-process)

**Under run.sh, do NOT run this yourself.** run.sh step 7 injects the pill into
`/tmp/v2/output/index.html` as soon as you write `podcast_meta.json`, and step 10 deploys the page.
Your job ends at the audio file + the metadata. Injecting and pushing on your own duplicates the
pill (two injections into the same page shipped two players on 2026-12-05) and pushes a page that
is missing whatever run.sh has not injected yet — on 2026-12-05 that page went live without its wire
ticker for ~8 minutes. The commands below are for a manual hotfix outside the pipeline only.

The podcast pill is NOT part of the template or render.py. It is injected by a standalone script AFTER render:

```bash
python3 ~/.hermes/profiles/luke/scripts/v2/inject/inject_podcast_pill.py \
    /tmp/v2/output/index.html \
    "podcasts/lead_<date_iso>.ogg" \
    <duration_sec> \
    --output /tmp/v2/output/index.html
```

The injector is **idempotent**: it strips its own previous blocks before injecting, so running it
twice leaves one pill (and replaces a stale pill instead of stacking it). If you touch
`inject_podcast_pill.py`, run its regression test first:

```bash
python3 scripts/inject/test_idempotency.py
```

The injector:
- Adds **CSS** before `</head>` — uses ONLY Lux CSS variables (`--rule`, `--lux`, `--ember`, `--type`, `--type-dim`, `--muted`, `--sans`)
- Adds the **pill HTML** right before the lead article's `</article>` — sits under the lead title/summary. The pill is a `<button>` (NOT an `<a>` link), with a hidden `<audio>` element and minimal JS toggling play/pause inline.
- The pill includes: animated waveform SVG icon · "Podcast Pill" label · "·" · "The Divide" show name · duration string
- Click toggles playback in-page (no new tab). A thin progress bar slides under the pill during playback.
- CSS uses `<style>` tags injected before `</head>`; JS is injected before `</body>`.
- **Known compatibility:** the `timeupdate` event listener uses event delegation (`document.addEventListener('timeupdate', ..., true)`) — this works because the `<audio>` is in the DOM when created. If the audio element is added dynamically after page load, the listener still fires.

## Design constraints (non-negotiable)

The podcast pill must be **visible but not invasive**:
- **Use ONLY Lux CSS variables** — never custom colors, backgrounds, or fonts
- **Minimal footprint** — inline-flex, small font (10px), subtle border, rounded pill shape
- **No layout impact** — sits under the lead article without changing margins, padding, or flow
- **Hover effect only** — border and text color shift to `var(--lux)` on hover
- **No changes to any other page element** — masthead, lead zone, sections, trending, footer must render exactly as before

## Output
- `/tmp/v2/podcasts/lead_<date_iso>.ogg` — the audio file
- `/tmp/v2/podcast_meta.json` — metadata for the injector step