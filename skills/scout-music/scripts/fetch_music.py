#!/usr/bin/env python3
"""Waves & Weights harvester — deterministic candidate harvest for the AI music &
speech/voice scout of Lux in Tenebris.

Free APIs only (HuggingFace, GitHub, arXiv, Hacker News), stdlib only, no LLM.
Prints a human digest and writes the machine-readable candidates to --output-json.

Usage:
    python3 fetch_music.py [--output-json /tmp/v2/music_candidates.json] [--days 4]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

TIMEOUT = 30
UA = {"User-Agent": "lux-scout-music/1.0 (+https://luxintenebris.news)"}

# Models/music side
MUSIC_SEARCHES = ["music", "song", "singing", "text-to-music", "audio-generation", "ace-step", "yue"]
# Speech/voice side
SPEECH_SEARCHES = ["tts", "voice", "speech", "speech-to-speech", "voice-cloning", "asr"]
PIPELINE_TAGS = ["text-to-audio", "audio-to-audio", "text-to-speech"]
# "closed product" names — used only to annotate, never to filter
CLOSED_HINTS = re.compile(r"(?i)suno|udio|elevenlabs|musicfx|lyria|stable\s?audio\s?3|minimax|kling")
QUANT_RE = re.compile(r"(?i)(gguf|mlx|onnx|openvino|awq|exl2?|int4|int8|fp16|bf16|q[2-8]_|q[2-8]\.|quanto|ggml)")
KNOWN_FAMILIES = re.compile(
    r"(?i)(ace-?step|ace-?music|yue|heartmula|diffrhythm|stable-audio|musicgen|audiocraft|"
    r"riffusion|inspiremusic|songgen|melodyflow|tango|magnet|audiox|mustango|demucs|muq|clap|"
    r"moshi|kyutai|kokoro|dia-|chatterbox|csm|zonos|orpheus|openaudio|index-?tts|vibevoice|"
    r"higgs|step-audio|kimi-audio|qwen.*(audio|tts|omni)|voxtral|moss-tts|thinksound|f5-tts|"
    r"xtts|bark|parler|whisper|moonshine|cosyvoice|spark-tts|maya1|neutts)")
PAPER_RE = re.compile(
    r"\b(music|musical|audio|sound|speech|tts|text-to-speech|voice|vocal|singing|song|acoustic|"
    r"melody|instrument|stem|separation|speaker|codec|sonic)\b", re.I)

ERRORS: list[str] = []


def _get(url: str, accept: str = "application/json") -> str:
    req = urllib.request.Request(url, headers={**UA, "Accept": accept})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")


def jget(url: str):
    try:
        return json.loads(_get(url))
    except Exception as e:  # noqa: BLE001 - a dead source must not kill the harvest
        ERRORS.append(f"{url.split('?')[0]} -> {type(e).__name__}: {e}")
        return None


def tget(url: str):
    try:
        return _get(url, accept="application/xml,text/xml,*/*")
    except Exception as e:  # noqa: BLE001
        ERRORS.append(f"{url.split('?')[0]} -> {type(e).__name__}: {e}")
        return None


def age_days(stamp: str) -> float | None:
    if not stamp:
        return None
    try:
        d = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return round((dt.datetime.now(dt.timezone.utc) - d).total_seconds() / 86400, 1)
    except Exception:  # noqa: BLE001
        return None


def hf_model(entry: dict) -> dict:
    mid = entry.get("modelId") or entry.get("id") or ""
    created = (entry.get("createdAt") or "")[:10]
    return {
        "kind": "model",
        "id": mid,
        "url": f"https://huggingface.co/{mid}",
        "pipeline_tag": entry.get("pipeline_tag") or "",
        "created": created,
        "age_days": age_days(entry.get("createdAt") or ""),
        "last_modified": (entry.get("lastModified") or "")[:10],
        "downloads": entry.get("downloads"),
        "likes": entry.get("likes"),
        "tags": [t for t in (entry.get("tags") or []) if t not in ("transformers", "safetensors", "pytorch")][:8],
        "quantized": bool(QUANT_RE.search(mid)),
        "known_family": bool(KNOWN_FAMILIES.search(mid)),
        "closed_hint": bool(CLOSED_HINTS.search(mid)),
        # "notable" = there is evidence anyone uses it; unproven fresh uploads are kept
        # (they can still be the day's story) but ranked below and marked in the digest.
        "notable": (entry.get("likes") or 0) >= 5 or (entry.get("downloads") or 0) >= 500,
    }


def harvest_hf_models(days: int) -> list[dict]:
    out: dict[str, dict] = {}
    urls = []
    for tag in PIPELINE_TAGS:
        for sort in ("createdAt", "trendingScore"):
            urls.append(
                f"https://huggingface.co/api/models?pipeline_tag={urllib.parse.quote(tag)}"
                f"&sort={sort}&direction=-1&limit=40"
            )
    for term in MUSIC_SEARCHES + SPEECH_SEARCHES:
        urls.append(
            f"https://huggingface.co/api/models?search={urllib.parse.quote(term)}"
            f"&sort=createdAt&direction=-1&limit=25&full=false"
        )
    for u in urls:
        data = jget(u)
        if not isinstance(data, list):
            continue
        for entry in data:
            rec = hf_model(entry)
            if not rec["id"]:
                continue
            prev = out.get(rec["id"])
            # keep the richest record (trending rows carry downloads/likes)
            if prev is None or (rec["downloads"] or 0) > (prev["downloads"] or 0):
                out[rec["id"]] = rec
        time.sleep(0.4)
    recs = list(out.values())
    fresh = [r for r in recs if (r["age_days"] or 999) <= max(days, 3)]
    fresh.sort(key=lambda r: (not r["known_family"], not r["notable"], not r["quantized"], r["age_days"] or 999))
    return fresh


def harvest_hf_datasets() -> list[dict]:
    out: dict[str, dict] = {}
    for term in ("music", "audio", "speech", "voice", "song"):
        for sort in ("createdAt", "trendingScore"):
            data = jget(
                f"https://huggingface.co/api/datasets?search={urllib.parse.quote(term)}"
                f"&sort={sort}&direction=-1&limit=15"
            )
            if isinstance(data, list):
                for e in data:
                    ds = e.get("id") or ""
                    if ds:
                        out[ds] = {
                            "kind": "dataset",
                            "id": ds,
                            "url": f"https://huggingface.co/datasets/{ds}",
                            "created": (e.get("createdAt") or "")[:10],
                            "age_days": age_days(e.get("createdAt") or ""),
                            "downloads": e.get("downloads"),
                            "likes": e.get("likes"),
                            "tags": (e.get("tags") or [])[:6],
                        }
            time.sleep(0.4)
    recs = sorted(out.values(), key=lambda r: (r["age_days"] or 999))
    return [r for r in recs if (r["age_days"] or 999) <= 21]


def harvest_hf_papers(days: int) -> list[dict]:
    data = jget("https://huggingface.co/api/daily_papers?limit=50")
    if not isinstance(data, list):
        return []
    out = []
    for p in data:
        paper = p.get("paper") or {}
        title = (paper.get("title") or "").strip()
        if not title or not PAPER_RE.search(title):
            continue
        pid = paper.get("id") or ""
        out.append(
            {
                "kind": "paper",
                "id": pid,
                "title": title,
                "url": f"https://huggingface.co/papers/{pid}" if pid else "",
                "arxiv_url": f"https://arxiv.org/abs/{pid}" if pid else "",
                "published": (paper.get("publishedAt") or "")[:10],
                "age_days": age_days(paper.get("publishedAt") or ""),
                "upvotes": paper.get("upvotes"),
                "summary": (paper.get("summary") or "")[:400],
            }
        )
    return [r for r in out if (r["age_days"] or 999) <= max(days, 4)]


def _github_token() -> str:
    for env in ("GITHUB_TOKEN", "GH_TOKEN"):
        tok = os.environ.get(env) or ""
        if tok.strip():
            return tok.strip()
    try:  # ambient gh login is the reliable source on this machine
        import subprocess

        out = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=15, check=False
        )
        tok = (out.stdout or "").strip()
        if out.returncode == 0 and tok:
            return tok
    except Exception:  # noqa: BLE001 - no gh, no token: fall back to unauthenticated
        pass
    return ""


def gh_search(url: str, tries: int = 3):
    """GitHub search with backoff: the search API allows 30 req/min authenticated
    (~10 unauthenticated), and a concurrent run (another harvester, e.g. a manual
    test while the daily pipeline is going) can eat the quota mid-loop. A 403 here
    is 'wait and retry', never 'no news'."""
    for attempt in range(tries):
        data = jget(url)
        msg = str((data or {}).get("message", "")).lower() if isinstance(data, dict) else ""
        if "rate limit" in msg and attempt < tries - 1:
            ERRORS.append(f"github backoff {attempt + 1}: {msg} — retrying in {25 * (attempt + 1)}s")
            time.sleep(25 * (attempt + 1))
            continue
        return data
    return None


def harvest_github(days: int) -> list[dict]:
    since = (dt.date.today() - dt.timedelta(days=max(days, 3))).isoformat()
    topics = [
        "music-generation",
        "text-to-audio",
        "audio-generation",
        "tts",
        "text-to-speech",
        "speech-synthesis",
        "voice-cloning",
        "audio-processing",
        "music-information-retrieval",
        "source-separation",
    ]
    token = _github_token()
    wait = 0.5 if token else 10.0  # unauthenticated search API: ~10 requests/minute
    out: dict[str, dict] = {}
    for topic in topics:
        q = urllib.parse.quote(f"topic:{topic} pushed:>{since}")
        data = gh_search(
            f"https://api.github.com/search/repositories?q={q}&sort=stars&order=desc&per_page=20"
        )
        if isinstance(data, dict):
            if data.get("message"):  # rate limit / auth issue that survived the retries
                ERRORS.append(f"github {topic}: {data.get('message')} — topic skipped")
                if not token:
                    break  # unauthenticated: no point burning the remaining topics
            for r in data.get("items") or []:
                full = r.get("full_name") or ""
                if not full:
                    continue
                out[full] = {
                    "kind": "repo",
                    "id": full,
                    "url": r.get("html_url") or f"https://github.com/{full}",
                    "topic": topic,
                    "description": (r.get("description") or "")[:220],
                    "stars": r.get("stargazers_count"),
                    "pushed": (r.get("pushed_at") or "")[:10],
                    "created": (r.get("created_at") or "")[:10],
                    "age_days": age_days(r.get("pushed_at") or ""),
                    "license": ((r.get("license") or {}) or {}).get("spdx_id") or "",
                    "homepage": r.get("homepage") or "",
                    "known_family": bool(KNOWN_FAMILIES.search(full + " " + (r.get("description") or ""))),
                }
        time.sleep(wait)
    recs = sorted(out.values(), key=lambda r: (not r["known_family"], -(r["stars"] or 0)))
    return recs


ARXIV_QUERIES = [
    'cat:cs.SD AND abs:music',
    'cat:eess.AS AND abs:music',
    'abs:"text-to-music"',
    'abs:"music generation"',
    'abs:"singing voice"',
    'cat:cs.SD AND abs:"source separation"',
    'cat:eess.AS AND abs:speech',
    'abs:"text-to-speech"',
    'abs:"voice cloning"',
    'abs:"speech-to-speech"',
    'abs:"zero-shot TTS"',
]


def harvest_arxiv(days: int) -> list[dict]:
    out: dict[str, dict] = {}
    for q in ARXIV_QUERIES:
        url = (
            "https://export.arxiv.org/api/query?search_query="
            + urllib.parse.quote(q.replace(" ", "+"), safe=":+")
            + "&sortBy=submittedDate&sortOrder=descending&max_results=25"
        )
        xml = tget(url)
        if not xml:
            continue
        for entry in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
            def field(tag: str) -> str:
                m = re.search(rf"<{tag}>(.*?)</{tag}>", entry, re.S)
                return re.sub(r"\s+", " ", m.group(1)).strip() if m else ""

            aid = re.sub(r"v\d+$", "", field("id").rsplit("/", 1)[-1])
            published = field("published")[:10]
            if not aid or aid in out:
                continue
            age = age_days(published)
            if age is None or age > max(days, 4):
                continue
            out[aid] = {
                "kind": "paper",
                "id": aid,
                "title": field("title"),
                "url": f"https://arxiv.org/abs/{aid}",
                "published": published,
                "age_days": age,
                "query": q,
                "authors": [
                    re.sub(r"\s+", " ", a).strip()
                    for a in re.findall(r"<name>(.*?)</name>", entry, re.S)
                ][:4],
                "summary": field("summary")[:400],
            }
        time.sleep(3.2)  # arXiv asks for ~3s between calls
    return sorted(out.values(), key=lambda r: r["published"], reverse=True)


def harvest_hn() -> list[dict]:
    out: dict[str, dict] = {}
    for q in ("music model", "voice model", "tts model", "text to speech"):
        data = jget(
            "https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=15&query="
            + urllib.parse.quote(q)
        )
        for h in (data or {}).get("hits", []):
            title = h.get("title") or ""
            if not title or not PAPER_RE.search(title):
                continue
            oid = str(h.get("objectID"))
            out[oid] = {
                "kind": "hn",
                "id": oid,
                "title": title,
                "url": h.get("url") or f"https://news.ycombinator.com/item?id={oid}",
                "hn_url": f"https://news.ycombinator.com/item?id={oid}",
                "points": h.get("points"),
                "comments": h.get("num_comments"),
                "created": (h.get("created_at") or "")[:10],
                "age_days": age_days(h.get("created_at") or ""),
            }
        time.sleep(0.5)
    return [r for r in out.values() if (r["age_days"] or 999) <= 4]


def digest(res: dict) -> str:
    lines = []
    w = res["window"]
    lines.append(f"WAVES & WEIGHTS HARVEST — window {w['from']} → {w['to']} ({w['days']}d back)")
    models = res["hf_models"]
    fresh = [m for m in models if (m["age_days"] or 999) <= 2]
    lines.append(
        f"\n■ HF MODELS: {len(models)} candidates, {len(fresh)} from the last 48h "
        f"(★ = known family, ⚡ = quantized/port, · = no usage yet)"
    )
    for m in models[:22]:
        mark = (
            ("★" if m["known_family"] else " ")
            + ("⚡" if m["quantized"] else " ")
            + ("·" if not m["notable"] else " ")
        )
        lines.append(
            f"  {mark} {m['created']} ({m['age_days']}d) {m['id']} [{m['pipeline_tag']}]"
            f" dl={m['downloads']} likes={m['likes']}"
        )
    ds = res["hf_datasets"]
    if ds:
        lines.append(f"\n■ HF DATASETS: {len(ds)} candidates")
        for d in ds[:10]:
            lines.append(f"   {d['created']} {d['id']} dl={d['downloads']} likes={d['likes']}")
    lines.append(f"\n■ HF DAILY PAPERS (audio/music/voice): {len(res['hf_papers'])}")
    for p in res["hf_papers"][:10]:
        lines.append(f"   {p['published']} ↑{p['upvotes']} {p['title'][:100]} — {p['url']}")
    gh = res["github_repos"]
    lines.append(f"\n■ GITHUB (pushed in window): {len(gh)} repos")
    for r in gh[:15]:
        mark = "★" if r["known_family"] else " "
        lines.append(
            f"  {mark} {r['pushed']} {r['stars']}★ {r['id']} [{r['topic']}/{r['license']}] {r['description'][:80]}"
        )
    ax = res["arxiv"]
    lines.append(f"\n■ ARXIV: {len(ax)} papers")
    for p in ax[:18]:
        lines.append(f"   {p['published']} {p['title'][:100]} — {p['url']}")
    hn = res["hn"]
    if hn:
        lines.append(f"\n■ HACKER NEWS (last 4d): {len(hn)}")
        for h in hn[:8]:
            lines.append(f"   {h['created']} {h['points']}pts {h['title'][:90]} — {h['hn_url']}")
    if res["errors"]:
        lines.append(f"\n⚠ SOURCE ERRORS ({len(res['errors'])}) — a dead source is not 'no news':")
        for e in res["errors"][:12]:
            lines.append(f"   {e}")
    lines.append(
        "\nNEXT: judge from these candidates + web_search/x_search for confirmation; keep ≥70% open,"
        " 6-10 items, beat=\"music\", real URLs only."
    )
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-json", default="/tmp/v2/music_candidates.json")
    ap.add_argument("--days", type=int, default=4, help="how far back candidates may be dated")
    ap.add_argument("--quiet", action="store_true", help="write JSON only, no digest")
    args = ap.parse_args()

    today = dt.date.today()
    res = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "window": {
            "from": (today - dt.timedelta(days=args.days)).isoformat(),
            "to": today.isoformat(),
            "days": args.days,
        },
        "hf_models": harvest_hf_models(args.days),
        "hf_datasets": harvest_hf_datasets(),
        "hf_papers": harvest_hf_papers(args.days),
        "github_repos": harvest_github(args.days),
        "arxiv": harvest_arxiv(args.days),
        "hn": harvest_hn(),
        "errors": ERRORS,
    }
    try:
        os.makedirs(os.path.dirname(args.output_json) or ".", exist_ok=True)
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    except Exception as e:  # noqa: BLE001
        print(f"could not write {args.output_json}: {e}", file=sys.stderr)
    if not args.quiet:
        print(digest(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
