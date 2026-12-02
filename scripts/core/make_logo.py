#!/usr/bin/env python3
"""Generate the Lux in Tenebris logo — faithful to the newspaper's own style.

Everything comes from the live design tokens, not from taste:
  colours  --ink #0e0e10 · --type #ece6dc · --type-dim #b6afa3 · --muted #827d73
           --lux #f0a23c · --ember #ff6b35
  fonts    --serif Newsreader (wordmark) · --sans Inter (tagline)
  motifs   the masthead's two-tone nameplate ("LVX IN" + "TENEBRIS" in --lux),
           the rule-double under it, the ◆ separator, "Est. MMXXVI" from the ears

Type is converted to OUTLINES with fontTools, so the SVG has no font dependency
and rasterises identically in every renderer at every size.

Layout is computed, not eyeballed: every element reports its bounding box to a
Canvas, which then translates the whole group so it is centred with equal
margins. That is what makes "is it centred?" a measurement instead of an opinion.

Outputs (assets/logo/):
  lux-logo-badge.svg/.png       square badge — Telegram bot + channel avatar
  lux-logo-wordmark.svg/.png    horizontal lockup — site header, social, OG
"""
from __future__ import annotations

import math
import pathlib
import sys

from fontTools.misc.transform import Transform
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

FONT_DIR = pathlib.Path("/home/nttluke/ai-news-deploy/fonts")
OUT_DIR = pathlib.Path("/home/nttluke/lux-in-tenebris-pipeline/assets/logo")

INK = "#0e0e10"
TYPE = "#ece6dc"
TYPE_DIM = "#b6afa3"
MUTED = "#827d73"
LUX = "#f0a23c"
EMBER = "#ff6b35"
TAGLINE = "#c9c2b4"   # --type-dim lifted one step: legible at avatar sizes

SPACE_EM = 0.28       # tighter than the font's space, as the masthead sets it

_fonts: dict[str, TTFont] = {}


def load_font(name: str) -> TTFont:
    if name not in _fonts:
        matches = sorted(FONT_DIR.glob(f"{name}-latin-*-normal.woff2"))
        if not matches:
            raise SystemExit(f"font non trovato: {name} in {FONT_DIR}")
        _fonts[name] = TTFont(matches[-1])   # heaviest weight available
    return _fonts[name]


class Face:
    def __init__(self, name: str):
        self.font = load_font(name)
        self.upem = self.font["head"].unitsPerEm
        self.cmap = self.font.getBestCmap() or {}
        self.glyphset = self.font.getGlyphSet()
        # cap height from the real ink of the capital, not from sCapHeight: the
        # OS/2 value carries side bearings and overshoot, and every millimetre of
        # error in it becomes an off-centre logo
        bp = BoundsPen(self.glyphset)
        gn = self.cmap.get(ord("H")) or self.cmap.get(ord("L"))
        if gn:
            self.glyphset[gn].draw(bp)
            self.cap = bp.bounds[3] if bp.bounds else int(self.upem * 0.70)
        else:
            self.cap = int(self.upem * 0.70)

    def _adv(self, ch: str, size: float, tracking: float) -> float:
        if ch == " ":
            return size * SPACE_EM + tracking
        gn = self.cmap.get(ord(ch))
        if gn is None:
            return size * 0.30 + tracking
        return self.glyphset[gn].width * size / self.upem + tracking

    def cap_height(self, size: float) -> float:
        return self.cap * size / self.upem

    def ink_box(self, s: str, size: float) -> tuple[float, float]:
        """Exact ink top and bottom of this run, as offsets from the baseline.

        Measured from the glyphs actually drawn, not from a single capital: the
        tallest letter in 'LVX IN TENEBRIS' is not necessarily the 'H' I sampled,
        and a 2px error in the box is a logo that sits 2px off centre.
        """
        scale = size / self.upem
        tops, bots = [], []
        for ch in s:
            gn = self.cmap.get(ord(ch))
            if not gn:
                continue
            bp = BoundsPen(self.glyphset)
            self.glyphset[gn].draw(bp)
            if bp.bounds:
                bots.append(bp.bounds[1] * scale)
                tops.append(bp.bounds[3] * scale)
        if not tops:
            return -self.cap_height(size), 0.0
        return -max(tops), -min(bots)

    def measure(self, text: str, size: float, tracking: float = 0.0) -> float:
        return sum(self._adv(c, size, tracking) for c in text)

    def paths(self, text: str, size: float, x: float, baseline: float,
              tracking: float = 0.0) -> str:
        scale = size / self.upem
        parts, cursor = [], x
        for ch in text:
            if ch != " ":
                gn = self.cmap.get(ord(ch))
                if gn:
                    pen = SVGPathPen(self.glyphset)
                    self.glyphset[gn].draw(
                        TransformPen(pen, Transform(scale, 0, 0, -scale, cursor, baseline)))
                    d = pen.getCommands()
                    if d:
                        parts.append(d)
            cursor += self._adv(ch, size, tracking)
        return " ".join(parts)

    def fit(self, text: str, target: float, start: float, tracking_ratio: float = 0.0) -> float:
        size = start
        while size > 8 and self.measure(text, size, size * tracking_ratio) > target:
            size -= 1
        return size


class Canvas:
    """Collects SVG elements and their true bounding boxes, then centres them."""

    def __init__(self, width: float, height: float):
        self.w, self.h = width, height
        self.items: list[tuple[tuple[float, float, float, float], str]] = []

    def add(self, bbox, svg: str) -> None:
        self.items.append((bbox, svg))

    def bbox(self):
        xs0 = min(b[0] for b, _ in self.items)
        ys0 = min(b[1] for b, _ in self.items)
        xs1 = max(b[2] for b, _ in self.items)
        ys1 = max(b[3] for b, _ in self.items)
        return xs0, ys0, xs1, ys1

    def translate(self, dx: float, dy: float) -> str:
        inner = "\n    ".join(svg for _, svg in self.items)
        if dx or dy:
            return f'<g transform="translate({dx:.2f},{dy:.2f})">\n    {inner}\n  </g>'
        return f'<g>\n    {inner}\n  </g>'

    def centring(self) -> tuple[float, float]:
        """The translate that centres the union bbox in the canvas."""
        x0, y0, x1, y1 = self.bbox()
        return ((self.w - (x1 - x0)) / 2 - x0, (self.h - (y1 - y0)) / 2 - y0)

    def centred_group(self) -> str:
        """Centre the union bbox in the canvas — equal margins, both axes."""
        return self.translate(*self.centring())


def sun(canvas: Canvas, cx: float, horizon: float, r_disc: float, r_in: float,
        r_out: float, count: int, spread: float, ray_w: float,
        horizon_half: float) -> None:
    """A half-sun on a horizon with a fan of rays: 'lux' inside the dark."""
    pts_all = []
    start = -(spread / 2)
    step = spread / (count - 1) if count > 1 else 0
    for i in range(count):
        a = math.radians(start + i * step - 90)
        half = math.radians(ray_w / 2)
        pts = []
        for r, off in ((r_in, -half), (r_out, -half), (r_out, half), (r_in, half)):
            aa = a + off
            pts.append((cx + r * math.cos(aa), horizon + r * math.sin(aa)))
        frac = abs(i - (count - 1) / 2) / max(1, (count - 1) / 2)
        op = 0.95 - 0.5 * frac
        d = "M " + " L ".join(f"{x:.2f},{y:.2f}" for x, y in pts) + " Z"
        canvas.add((min(p[0] for p in pts), min(p[1] for p in pts),
                    max(p[0] for p in pts), max(p[1] for p in pts)),
                   f'<path d="{d}" fill="{LUX}" fill-opacity="{op:.2f}"/>')
        pts_all += pts
    canvas.add((cx - r_disc, horizon - r_disc, cx + r_disc, horizon),
               f'<path d="M {cx - r_disc:.1f},{horizon:.1f} '
               f'A {r_disc:.1f},{r_disc:.1f} 0 0 1 {cx + r_disc:.1f},{horizon:.1f} Z" '
               f'fill="url(#disc)"/>')
    canvas.add((cx - horizon_half, horizon - 1.5, cx + horizon_half, horizon + 1.5),
               f'<rect x="{cx - horizon_half:.1f}" y="{horizon - 1.5:.1f}" '
               f'width="{horizon_half * 2:.1f}" height="3" fill="{TYPE}"/>')


def diamond(canvas: Canvas, cx: float, cy: float, r: float, fill: str, op: float = 0.9) -> None:
    canvas.add((cx - r, cy - r, cx + r, cy + r),
               f'<path d="M {cx:.1f},{cy - r:.1f} L {cx + r:.1f},{cy:.1f} '
               f'L {cx:.1f},{cy + r:.1f} L {cx - r:.1f},{cy:.1f} Z" '
               f'fill="{fill}" fill-opacity="{op}"/>')


def text(canvas: Canvas, face: Face, s: str, size: float, x: float, baseline: float,
         fill: str, tracking: float = 0.0) -> float:
    d = face.paths(s, size, x, baseline, tracking)
    width = face.measure(s, size, tracking)
    # the declared box is the real ink of the glyphs drawn, so the canvas centring
    # is exact instead of approximately right
    top_off, bot_off = face.ink_box(s, size)
    canvas.add((x, baseline + top_off, x + width, baseline + bot_off),
               f'<path d="{d}" fill="{fill}"/>')
    return width


def defs(w: float, h: float, glow_cy: float, glow_r: float) -> str:
    return f"""  <defs>
    <radialGradient id="glow" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="{LUX}" stop-opacity=".24"/>
      <stop offset="45%" stop-color="{EMBER}" stop-opacity=".09"/>
      <stop offset="100%" stop-color="{LUX}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="disc" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{LUX}"/>
      <stop offset="100%" stop-color="{EMBER}"/>
    </linearGradient>
    <radialGradient id="vignette" cx="50%" cy="44%" r="74%">
      <stop offset="0%" stop-color="#16161a"/>
      <stop offset="100%" stop-color="{INK}"/>
    </radialGradient>
  </defs>
  <rect width="{w:g}" height="{h:g}" fill="url(#vignette)"/>
  <circle cx="{w / 2:g}" cy="{glow_cy:g}" r="{glow_r:g}" fill="url(#glow)"/>"""


def svg_wrap(w: float, h: float, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:g} {h:g}" '
            f'width="{w:g}" height="{h:g}" role="img" '
            f'aria-label="Lux in Tenebris — AI dispatches from the dark">\n'
            f'  <title>Lux in Tenebris</title>\n  <g>\n  {body}\n  </g>\n</svg>\n')


def badge(level: str = "full", mark: bool = True) -> str:
    """Square badge in four declared levels:

      full     sun + name + tagline + dateline   → 1024/512, where the micro-line reads
      compact  sun + name + tagline              → 256, dateline would be a smudge
      mark     sun + name                        → 180, tagline becomes texture not text
      dot      sun alone, fewer and fatter rays   → 128/64, where hairline serifs and
                                                   1px rules cannot survive at all

    `mark=False` drops the sun and keeps the typographic lockup identical:
    name, rule-double, tagline, dateline — same sizes, same spacing.

    The level is declared rather than implied so no size silently ships an
    illegible element.
    """
    if level not in ("full", "compact", "mark", "dot"):
        raise ValueError(f"livello sconosciuto: {level}")
    if level == "dot" and not mark:
        raise ValueError("il livello 'dot' È il mark: non ha senso senza")
    size = 1024.0
    serif, sans = Face("newsreader"), Face("inter")
    c = Canvas(size, size)
    cx, horizon = size / 2, 424.0

    if level == "dot":
        # at 64px a hairline serif is a smudge and a 1px rule vanishes: the only
        # thing that survives is the mark itself, so the mark becomes the logo
        sun(c, cx, 512, r_disc=158, r_in=196, r_out=392, count=9,
            spread=172, ray_w=11.0, horizon_half=392)
        return svg_wrap(size, size, defs(size, size, 470, 430) + "\n  " + c.centred_group())

    if mark:
        sun(c, cx, horizon, r_disc=82, r_in=104, r_out=212, count=15,
            spread=168, ray_w=5.2, horizon_half=250)

    # nameplate: two lines, "TENEBRIS" in --lux exactly as .nameplate .lux does
    target, track = 636.0, 0.055
    s = min(serif.fit("LVX IN", target, 150, track), serif.fit("TENEBRIS", target, 150, track))
    text(c, serif, "LVX IN", s, cx - serif.measure("LVX IN", s, s * track) / 2, 604,
         TYPE, s * track)
    text(c, serif, "TENEBRIS", s, cx - serif.measure("TENEBRIS", s, s * track) / 2, 706,
         LUX, s * track)

    # .rule-double: 3px solid + 1px hairline, both in --type
    rw = 620.0
    c.add((cx - rw / 2, 746, cx + rw / 2, 749),
          f'<rect x="{cx - rw / 2:g}" y="746" width="{rw:g}" height="3" fill="{TYPE}"/>')
    c.add((cx - rw / 2, 753, cx + rw / 2, 754),
          f'<rect x="{cx - rw / 2:g}" y="753" width="{rw:g}" height="1" fill="{TYPE}" fill-opacity=".85"/>')

    if level != "mark":
        if level == "compact":
            tag, ts, base, track_tag = "AI DISPATCHES FROM THE DARK", 32.0, 812.0, 32.0 * 0.16
        else:
            tag, ts, base, track_tag = "AI DISPATCHES FROM THE DARK", 26.0, 814.0, 26.0 * 0.20
        tw = text(c, sans, tag, ts, cx - sans.measure(tag, ts, track_tag) / 2, base,
                  TAGLINE, track_tag)
        diamond(c, cx - tw / 2 - 50, base - 9, 9 if level == "compact" else 8, LUX)
        diamond(c, cx + tw / 2 + 50, base - 9, 9 if level == "compact" else 8, LUX)

    if level == "full":
        text(c, sans, "EST. MMXXVI", 19.0,
             cx - sans.measure("EST. MMXXVI", 19.0, 19.0 * 0.34) / 2, 888, TYPE_DIM, 19.0 * 0.34)

    # The glow is anchored to what it is meant to be light FROM, computed after
    # the centring translate: a fixed glow coordinate drifts off the sun (it sat
    # 38px low) and, once the sun is gone, reads as the ghost of the deleted mark
    dx, dy = c.centring()
    if mark:
        glow_cy, glow_r = horizon + dy, 316.0
    else:
        glow_cy, glow_r = (604 - serif.cap_height(s) + 706) / 2 + dy, 300.0
    return svg_wrap(size, size, defs(size, size, glow_cy, glow_r) + "\n  "
                    + c.translate(dx, dy))


def wordmark(mark: bool = True) -> str:
    w, h = 2000.0, 520.0
    serif, sans = Face("newsreader"), Face("inter")
    c = Canvas(w, h)

    target, track = 1210.0, 0.05
    size = serif.fit("LVX IN TENEBRIS", target, 210, track)
    cap = serif.cap_height(size)
    baseline = 300.0
    text_x = 0.0

    w1 = text(c, serif, "LVX IN ", size, text_x, baseline, TYPE, size * track)
    w2 = text(c, serif, "TENEBRIS", size, text_x + w1, baseline, LUX, size * track)
    total = w1 + w2

    # the sun marks the lockup, optically centred on the capitals — not floating
    # high above them and not sitting on the baseline as if it were a letter
    mark_gap, mark_w, r_out = 60.0, 192.0, 92.0
    mark_cx = text_x - mark_gap - mark_w / 2
    mark_r_disc = 36.0
    mark_horizon = (baseline - cap / 2) + (r_out / 2) - 1.5

    # the rule spans the WHOLE lockup so it shares one axis with the tagline:
    # a rule centred on the text while the tagline is centred on the lockup
    # leaves the two centres 70px apart, which reads as sloppiness
    lockup_x0 = text_x - mark_gap - mark_w if mark else text_x
    lockup_x1 = text_x + total
    c.add((lockup_x0, baseline + 44, lockup_x1, baseline + 47),
          f'<rect x="{lockup_x0:g}" y="{baseline + 44:g}" width="{lockup_x1 - lockup_x0:.1f}" height="3" fill="{TYPE}"/>')
    c.add((lockup_x0, baseline + 51, lockup_x1, baseline + 52),
          f'<rect x="{lockup_x0:g}" y="{baseline + 51:g}" width="{lockup_x1 - lockup_x0:.1f}" height="1" fill="{TYPE}" fill-opacity=".85"/>')

    # the tagline is centred on the whole lockup, matching the rule above
    tag, ts = "AI DISPATCHES FROM THE DARK", 34.0
    ttrack = ts * 0.20
    tw = sans.measure(tag, ts, ttrack)
    tag_x = (lockup_x0 + lockup_x1) / 2 - tw / 2
    text(c, sans, tag, ts, tag_x, baseline + 116, TAGLINE, ttrack)
    diamond(c, tag_x - 52, baseline + 104, 9, LUX)
    diamond(c, tag_x + tw + 52, baseline + 104, 9, LUX)

    if mark:
        sun(c, mark_cx, mark_horizon, r_disc=mark_r_disc, r_in=44, r_out=r_out, count=11,
            spread=150, ray_w=6.0, horizon_half=mark_w / 2)

    # halo anchored on the wordmark's own optical centre, computed after the
    # centring translate, so it stays behind the type in both variants
    dx, dy = c.centring()
    return svg_wrap(w, h, defs(w, h, (baseline - cap / 2) + dy, 250) + "\n  "
                    + c.translate(dx, dy))


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    logos = {
        "lux-logo-badge.svg": badge("full"),
        "lux-logo-badge-compact.svg": badge("compact"),
        "lux-logo-mark.svg": badge("mark"),
        "lux-logo-dot.svg": badge("dot"),
        "lux-logo-wordmark.svg": wordmark(),
        # typographic-only: same lockups with the sun removed, nothing else touched
        "lux-logo-badge-nomark.svg": badge("full", mark=False),
        "lux-logo-badge-compact-nomark.svg": badge("compact", mark=False),
        "lux-logo-wordmark-nomark.svg": wordmark(mark=False),
    }
    for name, svg in logos.items():
        (OUT_DIR / name).write_text(svg)
        print(f"  ✓ {name}  {len(svg)} byte")

    try:
        import cairosvg
    except ImportError:
        print("  (cairosvg assente: niente PNG)")
        return 0
    # Size ladder: the full badge carries the dateline, the compact one is for
    # anything at or below ~256px where that line would be an unreadable smudge.
    for src, dst, width in (
        ("lux-logo-badge.svg", "lux-logo-1024.png", 1024),
        ("lux-logo-badge.svg", "lux-logo-512.png", 512),
        ("lux-logo-badge-compact.svg", "lux-logo-256.png", 256),
        ("lux-logo-mark.svg", "lux-logo-180.png", 180),
        ("lux-logo-dot.svg", "lux-favicon-128.png", 128),
        ("lux-logo-dot.svg", "lux-favicon-64.png", 64),
        ("lux-logo-wordmark.svg", "lux-logo-wordmark.png", 2000),
        ("lux-logo-badge-nomark.svg", "lux-logo-nomark-1024.png", 1024),
        ("lux-logo-badge-nomark.svg", "lux-logo-nomark-512.png", 512),
        ("lux-logo-badge-compact-nomark.svg", "lux-logo-nomark-256.png", 256),
        ("lux-logo-wordmark-nomark.svg", "lux-logo-wordmark-nomark.png", 2000),
    ):
        cairosvg.svg2png(url=str(OUT_DIR / src), write_to=str(OUT_DIR / dst), output_width=width)
        print(f"  ✓ {dst}  {width}px")
    return 0


if __name__ == "__main__":
    sys.exit(main())
