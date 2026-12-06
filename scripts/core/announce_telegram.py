#!/usr/bin/env python3
"""Publish the daily Lux in Tenebris edition to a PUBLIC Telegram channel.

Broadcast-only by design: one message per release, sent by a dedicated bot to a
channel. No subscriber list, no polling, no webhook, no always-on process — the
channel does the fan-out, so there is nothing to rate-limit and nothing to host.
The bot must be an admin of the channel with "Post messages" (else 403).

Credentials come from the profile .env, never from the repo (which is public):
    TELEGRAM_PUBLIC_BOT_TOKEN=123456:AA...
    TELEGRAM_PUBLIC_CHANNEL=-1001234567890   (or @channelusername)

Telegram constraints this script respects:
  * photo caption  → 1024 characters; text message → 4096
  * photos by upload → 10 MB (by URL only 5 MB), so the local file is uploaded
  * 429 carries parameters.retry_after → wait that many seconds and retry
  * HTML parse mode → every &, <, > in a headline must be escaped
  * the bot cannot post if it is not an admin: that is an operator problem, and
    the error is reported as-is instead of being retried forever

Usage:
  announce_telegram.py --edition /tmp/v2/edition.json --image /tmp/v2/images/lead_2026-12-01.jpg
  announce_telegram.py --edition ... --dry-run          # builds and prints, sends nothing
Exit codes: 0 sent (or dry-run ok), 1 send failed, 2 misconfigured (no token/channel/edition)
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import time

CAPTION_LIMIT = 1024
TEXT_LIMIT = 4096
MAX_ATTEMPTS = 3

SITE_URL = "https://luxintenebris.news"


def esc(text: str) -> str:
    """Escape for parse_mode=HTML. Headlines really do contain & and <."""
    return html.escape(str(text or ""), quote=False)


def safe_cut(text: str, limit: int) -> str:
    """Truncate to `limit` chars without leaving a half-written HTML entity.

    Cutting '&amp;' in the middle produces literal junk in the channel, so if the
    cut would land inside an entity, back up to before the '&'.
    """
    if len(text) <= limit:
        return text
    cut = text[: max(0, limit - 1)]
    amp = cut.rfind("&")
    if amp != -1 and ";" not in cut[amp:]:
        cut = cut[:amp]
    return cut.rstrip() + "…"


def count_stories(ed: dict) -> int:
    """Total stories, mirroring render.py's formula so the channel can never
    contradict the number the site prints in its masthead.

    render.py: lead + top_stories + section items + quick_hits + trending
    (github + huggingface) + free_models (openrouter + opencode_zen).
    """
    def n_items(obj):
        if isinstance(obj, dict):
            return len(obj.get("items") or [])
        if isinstance(obj, list):
            return len(obj)
        return 0

    total = 1 if ed.get("lead") else 0
    total += len(ed.get("top_stories") or [])

    sections = ed.get("sections") or {}
    if isinstance(sections, dict):
        total += sum(len(items or []) for items in sections.values())
    elif isinstance(sections, list):
        total += sum(len((sec or {}).get("items") or []) for sec in sections)

    total += len(ed.get("quick_hits") or [])

    trending = ed.get("trending") or {}
    if isinstance(trending, dict):
        for key in ("github", "huggingface"):
            total += n_items(trending.get(key))

    free_models = ed.get("free_models") or {}
    if isinstance(free_models, dict):
        for key in ("openrouter", "opencode_zen"):
            total += n_items(free_models.get(key))

    return total


def count_from_page(path: str):
    """Read the story count straight off the rendered page.

    Preferred over recomputing: the site is the single source of truth, so if
    render.py's formula ever changes the channel follows it automatically
    instead of quietly publishing a different number.
    """
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            page = fh.read()
    except OSError:
        return None
    m = re.search(r">\s*(\d+)\s+stories", page)
    if not m:
        m = re.search(r"(\d+)\s+stories", page)
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def build_caption(ed: dict, site: str, image: bool = True, stories=None, podcast=False) -> str:
    """Build the channel caption.

    Newspaper-style layout using only what Telegram's HTML parse mode allows
    (b, i, u, s, a, code, blockquote): a masthead with a double rule, a unified
    dateline, an uppercase kicker above a bold headline, a meta line and a CTA.
    No fonts, colours, letter-spacing or <hr> exist in Telegram, so the "newspaper"
    look is carried by type hierarchy and rules, nothing else.

    All operator-facing strings are ENGLISH (the channel is public and English).
    """
    issue = ed.get("issue_no") or ""
    date_human = ed.get("date_human") or ed.get("date_iso") or ""
    lead = ed.get("lead") or {}
    kicker = lead.get("kicker") or ""
    title = lead.get("title") or ""

    stories = count_stories(ed) if stories in (None, "") else stories
    sections = ed.get("sections") or {}
    n_sections = len(sections) if isinstance(sections, (dict, list)) else 0

    # No rules: the ━ glyph wraps on mobile and breaks the layout, so the
    # masthead + dateline carry the hierarchy on their own.
    masthead = "🗞️ <b>LVX IN TENEBRIS</b>"
    dateline = f"<i>AI dispatches · {esc(date_human)} · No. {esc(issue)}</i>"
    head_block = f"{masthead}\n{dateline}"

    blocks = [head_block]

    if title:
        # Kicker (section) in uppercase above the headline — newspaper convention.
        # Uppercase BEFORE escaping: uppercasing '&amp;' would yield the invalid
        # entity '&AMP;' and Telegram would reject the caption.
        head_lines = []
        if kicker:
            head_lines.append(f"<i>{esc(kicker.upper())}</i>")
        head_lines.append(f"<b>{esc(title)}</b>")
        blocks.append("\n".join(head_lines))

    meta = [f"{stories} stories"]
    if n_sections:
        meta.append(f"{n_sections} sections")
    if podcast:
        meta.append("🎧 Podcast Pill")
    blocks.append(" · ".join(meta))

    blocks.append(f'▶️ <a href="{site}/?ed={esc(issue)}">Read the full edition</a>')

    caption = "\n\n".join(blocks)
    if len(caption) > CAPTION_LIMIT:
        caption = safe_cut(caption, CAPTION_LIMIT + 1)  # +1 leaves room for the ellipsis
    return caption


def to_mp3(path: str) -> str:
    """Telegram's sendAudio accepts mp3/m4a only. The podcast pill is an .ogg
    (Vorbis or Opus), so convert it to mp3 with ffmpeg; if the file is already
    mp3/m4a, or ffmpeg is unavailable, return what we have ('' means 'give up').
    """
    ext = os.path.splitext(path)[1].lower()
    if ext in (".mp3", ".m4a"):
        return path
    out = os.path.join(tempfile.gettempdir(),
                       "lux_podcast_" + os.path.basename(path).rsplit(".", 1)[0] + ".mp3")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", path,
             "-acodec", "libmp3lame", "-b:a", "128k", "-ac", "1", out],
            check=True, timeout=120,
        )
        return out if os.path.isfile(out) else ""
    except Exception:
        return ""


def probe_duration(path: str):
    """Duration in whole seconds via ffprobe, or None if it cannot be read."""
    try:
        res = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, timeout=30,
        )
        val = (res.stdout or "").strip()
        return int(float(val)) if val else None
    except Exception:
        return None


def parse_retry_after(payload: dict, headers) -> int:
    try:
        ra = payload.get("parameters", {}).get("retry_after")
        if ra:
            return int(ra)
    except Exception:
        pass
    try:
        ra = headers.get("Retry-After")
        if ra:
            return int(float(ra))
    except Exception:
        pass
    return 5


def call_api(api_base, token, method, *, data, files=None, timeout=30, sleep=time.sleep):
    """POST to the Bot API, honouring 429. Returns (ok, payload)."""
    import requests

    url = f"{api_base}/bot{token}/{method}"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            resp = requests.post(url, data=data, files=files, timeout=timeout)
        except Exception as exc:  # network problem: report, do not spin forever
            return False, {"error": f"{type(exc).__name__}: {exc}"}

        try:
            payload = resp.json()
        except Exception:
            payload = {"error": f"non-JSON response (HTTP {resp.status_code})"}

        if payload.get("ok"):
            return True, payload

        code = payload.get("error_code") or resp.status_code
        if code == 429 and attempt < MAX_ATTEMPTS:
            wait = parse_retry_after(payload, resp.headers)
            print(f"  ⏳ Telegram 429 — retry in {wait}s (attempt {attempt})")
            sleep(wait)
            continue
        return False, payload
    return False, {"error": "retry esauriti"}


def _send_audio(args, ed, audio_path: str) -> None:
    """Send the podcast as a playable second message (Telegram renders an inline
    audio player with title/performer/duration).

    Best-effort by design: the announcement is ALREADY published at this point, so
    any failure here is reported and swallowed — it must never turn a delivered
    release into a failed run.
    """
    issue = ed.get("issue_no") or ""
    mp3 = to_mp3(audio_path)
    if not mp3:
        print("announce: ⚠ podcast audio could not be converted to mp3 — skipped")
        return
    dur = probe_duration(mp3)
    data = {
        "chat_id": args.channel,
        "title": f"Lux in Tenebris — Podcast Pill · No. {issue}".strip(),
    }
    if dur:
        data["duration"] = str(dur)
    try:
        with open(mp3, "rb") as fh:
            ok, payload = call_api(
                args.api_base, args.token, "sendAudio",
                data=data, files={"audio": ("podcast.mp3", fh, "audio/mpeg")},
            )
    except OSError as exc:
        print(f"announce: ⚠ podcast audio could not be opened: {exc}")
        return
    if ok:
        res = payload.get("result") or {}
        mid = res.get("message_id") if isinstance(res, dict) else "?"
        print(f"announce: ✓ podcast published (message_id={mid}, {dur or '?'}s)")
    else:
        print(f"announce: ⚠ sendAudio rejected ({payload.get('error_code') or ''} {payload.get('description') or payload.get('error')}) — announcement stands")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Publish the daily edition to a Telegram channel")
    ap.add_argument("--edition", default="/tmp/v2/edition.json")
    ap.add_argument("--image", default="", help="lead illustration: uploaded if it exists")
    ap.add_argument("--site-url", default=SITE_URL)
    ap.add_argument("--stories", default=None, help="override the story count with this number")
    ap.add_argument("--page", default="", help="rendered index.html: read the story count from it (preferred)")
    ap.add_argument("--podcast", action="store_true", help="(deprecated) the mention now follows --audio")
    ap.add_argument("--audio", default="", help="podcast audio file (ogg/mp3): sent as a playable second message")
    ap.add_argument("--token", default=os.environ.get("TELEGRAM_PUBLIC_BOT_TOKEN", ""))
    ap.add_argument("--channel", default=os.environ.get("TELEGRAM_PUBLIC_CHANNEL", ""))
    ap.add_argument("--api-base", default=os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org"))
    ap.add_argument("--dry-run", action="store_true", help="build and print, send nothing")
    return _run(ap.parse_args(argv))


def _run(args) -> int:
    if not args.edition or not os.path.isfile(args.edition):
        print(f"announce: ✗ edition not found: {args.edition}")
        return 2
    try:
        with open(args.edition) as fh:
            ed = json.load(fh)
    except Exception as exc:
        print(f"announce: ✗ edition.json unreadable: {exc}")
        return 2

    image = args.image if args.image and os.path.isfile(args.image) else ""
    audio = args.audio if args.audio and os.path.isfile(args.audio) else ""
    stories = args.stories
    if not stories and args.page:
        from_page = count_from_page(args.page)
        if from_page:
            stories = from_page
    # The podcast mention is driven by the audio actually being present, never by
    # the flag alone: a caption advertising a podcast the channel cannot play is
    # worse than no mention at all.
    caption = build_caption(ed, args.site_url.rstrip("/"), image=bool(image),
                            stories=stories, podcast=bool(audio))

    if args.dry_run:
        print("announce: DRY RUN — nothing sent")
        print(f"  channel: {args.channel or '(not configured)'}")
        print(f"  image: {image or '(none, text only)'}")
        print(f"  podcast audio: {audio or '(none)'}")
        print(f"  stories: {stories or count_stories(ed)}"
              + (" (from site)" if args.page and stories else " (computed)"))
        print(f"  caption length: {len(caption)} chars (limit {CAPTION_LIMIT})")
        print("--- caption ---")
        print(caption)
        return 0

    if not args.token or not args.channel:
        missing = [n for n, v in (("TELEGRAM_PUBLIC_BOT_TOKEN", args.token),
                                  ("TELEGRAM_PUBLIC_CHANNEL", args.channel)) if not v]
        print(f"announce: ✗ missing configuration: {', '.join(missing)}")
        return 2

    # Preferred: upload the file (10 MB, no dependency on Telegram fetching a URL).
    if image:
        with open(image, "rb") as fh:
            ok, payload = call_api(
                args.api_base, args.token, "sendPhoto",
                data={"chat_id": args.channel, "caption": caption, "parse_mode": "HTML"},
                files={"photo": ("lead.jpg", fh, "image/jpeg")},
            )
        if ok:
            res = payload.get("result") or {}
            chat_id = (res.get("chat") or {}).get("id") if isinstance(res, dict) else None
            print(f"announce: ✓ photo published (message_id={res.get('message_id') if isinstance(res, dict) else '?'}, chat={chat_id or args.channel})")
            if audio:
                _send_audio(args, ed, audio)
            return 0
        print(f"announce: ⚠ sendPhoto rejected ({payload.get('error_code') or ''} {payload.get('description') or payload.get('error')}) — falling back to text only")

    text = caption
    if len(text) > TEXT_LIMIT:
        text = safe_cut(text, TEXT_LIMIT)
    ok, payload = call_api(
        args.api_base, args.token, "sendMessage",
        data={"chat_id": args.channel, "text": text, "parse_mode": "HTML",
              "disable_web_page_preview": "false"},
    )
    if ok:
        res = payload.get("result") or {}
        chat_id = (res.get("chat") or {}).get("id") if isinstance(res, dict) else None
        print(f"announce: ✓ message published (message_id={res.get('message_id') if isinstance(res, dict) else '?'}, chat={chat_id or args.channel}, text only)")
        return 0
    print(f"announce: ✗ publish failed: {payload.get('error_code') or ''} {payload.get('description') or payload.get('error')}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
