---
name: scout-music
description: "V2 scout: AI music + speech/voice — open models first."
---

# Scout V2 — Waves & Weights (AI Music & Voice)

## Mission
One section of Lux in Tenebris specialised in **audio AI**: music AND speech/voice.
Two families, one section:
- **Music** — song generation, instrumentals, karaoke/vocals, stem separation, mastering,
  music understanding, symbolic composition.
- **Speech & voice** — TTS, voice cloning, speech-to-speech and translation, real-time
  voice agents, voice isolation/restoration/dubbing, singing voice (which sits between
  the two), and speech recognition when the release is notable.
Open weights come FIRST in both halves: a downloadable model with a licence beats a
closed product demo of the same quality. The reader wants things they can actually run —
models, weights, quantizations, datasets, codecs, training recipes — plus the papers that
explain them. Closed products appear only as the yardstick open models are measured against.

## When to use
The orchestrator runs this scout once per edition (sequential, after the other scouts).
Trigger it by hand when you want a fresh set of music/voice candidates, or when the
pipeline lost this scout and you re-run just it.

## Output contract
Return ONLY a JSON array (no prose, no fences). Each element:
```json
{"title":"…","summary":"1–2 factual sentences — what it is, what it does, which licence/weights",
 "source":"HuggingFace | GitHub | arXiv | ISMIR | <lab blog> | <outlet>","url":"https://…","date":"YYYY-MM-DD","beat":"music","signal":1-5}
```
`beat` is always `"music"` — the editor uses it to place the item in the
**Waves & Weights** section, so getting it wrong sends music/voice news into the wrong beat.

## Step 1 — run the harvester (deterministic, no LLM)
```bash
python3 ~/.hermes/profiles/luke/skills/ai-news-v2/scout-music/scripts/fetch_music.py --output-json /tmp/v2/music_candidates.json
```
It curls free APIs (HuggingFace, GitHub, arXiv) and prints a digest. **This is your
spine**: it returns real URLs with real download/like/star counts and real upload
dates, so nothing has to be invented. Read the digest first, then spend the LLM
turns only on judging, verifying and writing — not on discovery.
If the script fails entirely, fall back to the curl commands in step 2.

## Step 2 — sources (what the harvester covers, and what to add by hand)

### A. Models & weights — the core of the section
- `https://huggingface.co/api/models?pipeline_tag=text-to-audio&sort=createdAt&direction=-1&limit=40`
  → today's new audio models. Pipeline tags worth keeping:
  `text-to-audio` (music/SFX), `audio-to-audio` (voice conversion, separation,
  restoration), `text-to-speech` (TTS, voice cloning), `automatic-speech-recognition`
  (only for a notable open release), `audio-classification`.
- The music tag alone misses most voice news — the harvester also queries the speech
  half explicitly: `?pipeline_tag=text-to-speech` and `?search=tts|voice|speech|`
  `speech-to-speech|voice-cloning|asr`, each with `sort=createdAt` and `sort=trendingScore`.
- same endpoint with `sort=trendingScore&direction=-1` → what the field is actually using.
- **Quantizations and re-hosts are news too** (this is the open-source signal that
  closed products never have): `modelId` matching `(?i)gguf|mlx|onnx|awq|exl|int4|int8|fp16|q4|q8`
  on a known music model = "runnable on a laptop". Flag them when they land within the window.
- Music-specific searches: `?search=music`, `?search=singing`, `?search=song`,
  `?search=text-to-music`, `?search=audio-generation` (all with `sort=createdAt` and
  `sort=trendingScore`).
- Datasets and training data (open-data priority):
  `https://huggingface.co/api/datasets?search=music&sort=trendingScore&direction=-1&limit=20`
- Demos & curiosities: `https://huggingface.co/spaces?search=music` (and `?search=voice`,
  `?search=tts`) — a Space is a credible primary source for "the model is live and playable",
  and it is where the genuinely odd-but-real stuff shows up (a model that sings in a dead
  language, a browser-only stem splitter, a dataset of field recordings). These are the
  section's "notizie/curiosità", not filler: same rule as everything else — a real artifact,
  a number, a URL.
- Known open-model families worth watching by name (a new release in one of these is
  automatically signal 4–5).
  **Music:** ACE-Step / ACE-Music, YuE / YuE2, HeartMuLa, DiffRhythm, Stable Audio Open,
  MusicGen / AudioCraft, Riffusion, InspireMusic, SongGen, MelodyFlow, Tango 2, MAGNeT,
  AudioX, Mustango, MuQ, CLAP, Demucs, open stem-separation tools.
  **Speech & voice:** Kyutai (Moshi/TTS), Kokoro, Dia, Chatterbox, CSM, Zonos, Orpheus,
  Fish / OpenAudio, IndexTTS, VibeVoice, Higgs Audio, Step-Audio, Kimi-Audio, Qwen-TTS /
  Qwen-Audio, Voxtral, MOSS-TTS, ThinkSound, F5-TTS, XTTS, CosyVoice, Whisper / Moonshine,
  real-time voice-conversion and voice-isolation models.
  **Tooling that makes them runnable:** audio.cpp, SGLang-omni, GGUF/MLX/ONNX ports,
  TTS-WebUI, ComfyUI audio/voice node packs, DAW integrations.

### B. Code & tooling (GitHub)
- `https://api.github.com/search/repositories?q=topic:music-generation+pushed:>YYYY-MM-DD&sort=stars&order=desc&per_page=30`
- same for `topic:text-to-audio`, `topic:audio-generation`, `topic:music-information-retrieval`.
- `https://github.com/trending` filtered to audio/music repos, and the Releases feed of
  the families above (a new version of ACE-Step or a ComfyUI node pack is news).
- ComfyUI/DAW integration counts: `comfyui audio`, `comfyui music` (nodes make open
  models usable — that is exactly this section's readership).

### C. Papers
- `https://export.arxiv.org/api/query?search_query=cat:cs.SD+AND+abs:music&sortBy=submittedDate&sortOrder=descending&max_results=40`
- variants: `cat:eess.AS AND abs:music`, `abs:"text-to-music"`, `abs:"music generation"`,
  `abs:"singing voice"`, `cat:cs.SD AND abs:"source separation"`, and for the speech half
  `cat:eess.AS AND abs:speech`, `abs:"text-to-speech"`, `abs:"voice cloning"`,
  `abs:"speech-to-speech"`, `abs:"zero-shot TTS"`.
- `https://huggingface.co/papers` — only the audio/music entries (filter titles with a
  **word-boundary** regex: `\b(music|audio|sound|speech|tts|singing|vocal|acoustic|melody|instrument)\b`;
  loose substring matching also fires on "compres**sing**", "under**sing**").
- Conferences/proceedings: **ISMIR** (`https://ismir.net`), ICASSP audio challenges,
  AES/D AFx when a page is reachable (aes.org returns 403 to curl — skip it, do not
  report a 403 as "no news").
- arXiv quirks: HTTPS only; `submittedDate:[...]` range queries return 0 — sort desc
  and filter dates in Python; the `published` field lags 1–2 days, so accept up to 4 days.

### D. Labs & community
- Blogs/GitHub orgs: `magenta` (Google), Stability AI, Meta AI (AudioCraft), NVIDIA
  research, Kyutai, Alibaba/Tongyi, ACE Studio, MuLa Labs — a model card plus a blog
  post is one story, not two (merge it).
- x_search (when available): handles `["huggingface","_akhaliq","StabilityAI","AIatMeta","GoogleDeepMind","NVIDIAAI","kyutai_labs","suno_ai_","udiomusic","elevenlabsio"]`
  plus queries like `("open weights" OR "music model" OR "audio model" OR "voice model" OR "TTS" OR "speech-to-speech" OR "voice cloning" OR "text to music") -filter:replies`.
  `@_akhaliq` announcing a model card is usually the earliest open-weights signal.
- Hacker News via `https://hn.algolia.com/api/v1/search_by_date?query=music%20model&tags=story`
  for the discussion angle ("why it matters" quotes).

## Step 3 — selection rules
- Target **6–10 items**, split between music and speech/voice as the day dictates (a
  quiet music day is normal — it is one section, not two, so a speech-heavy edition is
  fine). Hard floor: **≥70% must be open** (weights, code, dataset or paper-with-code).
  If the day is thin on open releases, publish 4–5 open items and fewer closed ones —
  never pad with closed product marketing.
- At most **one closed-product item per edition** (Suno/Udio/ElevenLabs/Lyria/MusicFX…),
  and only when it sets a benchmark open models are chasing — say so in the summary.
- Mix per edition, best first: (1) a fresh open-weights model (music or voice), (2) a paper
  that changes what models can do, (3) a runnable/quantized/tooling item, then papers and
  datasets. Interleave the two halves instead of dumping all music then all speech.
- **Not only papers — the section is news too.** At least half of a normal edition must be
  non-paper: releases and new versions, ports/quantizations, tooling and integrations, demos.
  Papers are capped at ~3 items unless the day is genuinely paper-heavy.
- **Keep one slot for a genuine curiosity** when one is real (a playable HF Space demo, a
  model doing something odd or impressive, a strange-but-useful dataset, a local run that
  shouldn't work but does). Requirements unchanged: a real artifact behind it, a number
  (downloads/stars/points), and a URL. Curiosities usually surface in HF Spaces, the HN
  threads and x_search — not on arXiv. Skip the slot when nothing real turns up: never
  manufacture a novelty to fill it.
- Prefer items with a **download, star, like or citation number**: a number is evidence
  that something is real. No numbers → lower signal.

## Signal guide
- New open-weights music/audio model, or a major new version of an established family: **5**
- Quantization/port of a known model, new training dataset, paper with SOTA on a public
  benchmark or a released checkpoint: **4**
- Solid methods paper, tooling/plugin release, re-hosting: **3**
- Closed product update, demo-only release, minor model card edit: **2**
- Opinion listicles, hype threads, no artifact: **1** (usually drop these)

## Rules
- Every `url` MUST come from the harvester output, a web_search/web_extract result, or
  an API response you actually got. School-listed URLs you did not fetch = drop the item.
  Never invent HuggingFace model ids or arXiv IDs, and never emit `null`/`""`/`"#"`.
- Dates in `[yesterday, today]`, except arXiv (up to 4 days back). A model card created
  weeks ago that you only just noticed is NOT today's news unless something changed
  (new version, quantization, trending spike) — then say what changed in the summary.
- Never publish a model as "open" without checking its card says so (licence tag or
  explicit "weights released"); an API-only or demo-only release is closed.
- Dedupe: same model via HF card + GitHub repo + blog post = ONE item, keep the most
  authoritative URL (HF card for a model, GitHub for code).
- Return `[]` if nothing real turns up. All content in ENGLISH.

## 🔴 FALLBACK — when the script, web_search or web_extract fail
Scanners block `curl | python3` pipes: always save to a file first, then parse.
```bash
curl -s "https://huggingface.co/api/models?pipeline_tag=text-to-audio&sort=createdAt&direction=-1&limit=30" -o /tmp/hf_music_new.json
curl -s "https://api.github.com/search/repositories?q=topic:music-generation+pushed:>$(date -d '-3 days' +%F)&sort=stars&per_page=30" -o /tmp/gh_music.json
curl -sL "https://export.arxiv.org/api/query?search_query=cat:cs.SD+AND+abs:music&sortBy=submittedDate&sortOrder=descending&max_results=40" -o /tmp/ax_music.xml
```
Then parse each saved file with a small Python snippet. GitHub's unauthenticated
search API allows ~10 requests/minute — space the calls out, and treat a 403 as
"rate limit", not as "nothing found".
