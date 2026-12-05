#!/usr/bin/env python3
"""Regression test for inject_podcast_pill.py — run it after touching the injector.

    python3 scripts/inject/test_idempotency.py

Why: run.sh step 7 injects the pill AND the podcast agent was also told to inject
it, so the injector ran twice on the same page and shipped two players, two CSS
blocks and two JS blocks (2026-12-05). The fix is strip-then-inject; this test is
what stops that from silently coming back.

Self-contained (no pipeline state needed). If today's render is present it is used
as an additional real-world fixture.
"""
from __future__ import annotations

import pathlib
import subprocess
import sys
import tempfile

INJECTOR = pathlib.Path(__file__).with_name("inject_podcast_pill.py")

FIXTURE = """<!DOCTYPE html>
<html lang="en">
<head>
  <title>LVX IN TENEBRIS — AI dispatches · TEST</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <div class="masthead"><div class="nameplate">LVX IN <span class="lux">TENEBRIS</span></div></div>
  <div class="wt"><span class="wt-track">wire ticker must survive</span></div>
  <div class="lead-zone">
    <article class="lead">
      <h1>Lead headline</h1>
      <p class="deck">Lead deck.</p>
    </article>
  </div>
  <section class="section"><h2>Section</h2></section>
</body>
</html>
"""

failures: list[str] = []


def counts(html: str) -> tuple[int, int, int, int]:
    """(pills, css blocks, js blocks, wire tickers)"""
    return (
        html.count('<div class="podcast-pill">'),
        html.count("Podcast Pill (inline player)"),
        html.count("function togglePodcast"),
        html.count('class="wt"'),
    )


def check(label: str, html: str, want: tuple[int, int, int, int],
          ogg: str | None = None) -> None:
    got = counts(html)
    ok = got == want
    extra = ""
    if ogg is not None:
        n = html.count(ogg)
        ok &= n == 1
        extra = f" | {ogg} x{n}"
    print(f"  {'✓' if ok else '✗'} {label:46} pill/css/js/wt={got} atteso={want}{extra}")
    if not ok:
        failures.append(label)


def inject(path: pathlib.Path, ogg: str, dur: int = 63) -> None:
    out = subprocess.run(
        [sys.executable, str(INJECTOR), str(path), ogg, str(dur), "--output", str(path)],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise SystemExit(f"injector failed: {out.stdout} {out.stderr}")


def main() -> int:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="pilltest."))

    page = tmp / "index.html"
    page.write_text(FIXTURE, encoding="utf-8")

    print("=== 1. pagine mai iniettate ===")
    check("partenza pulita", page.read_text(), (0, 0, 0, 1))
    inject(page, "podcasts/lead_2026-01-01.ogg")
    check("una iniezione", page.read_text(), (1, 1, 1, 1), "podcasts/lead_2026-01-01.ogg")

    print("\n=== 2. re-iniezione (il bug del 2026-12-05) ===")
    inject(page, "podcasts/lead_2026-01-01.ogg")
    check("seconda iniezione", page.read_text(), (1, 1, 1, 1), "podcasts/lead_2026-01-01.ogg")
    inject(page, "podcasts/lead_2026-01-01.ogg")
    check("terza iniezione", page.read_text(), (1, 1, 1, 1), "podcasts/lead_2026-01-01.ogg")

    print("\n=== 3. il pill di ieri viene sostituito, non impilato ===")
    inject(page, "podcasts/lead_2026-01-02.ogg")
    html = page.read_text()
    check("pill di oggi", html, (1, 1, 1, 1), "podcasts/lead_2026-01-02.ogg")
    stale = html.count("lead_2026-01-01.ogg")
    print(f"  {'✓' if stale == 0 else '✗'} ogg precedente rimosso (trovato x{stale})")
    if stale:
        failures.append("stale ogg kept")

    print("\n=== 4. un doppione gia' presente viene sanato ===")
    broken = tmp / "broken.html"
    once = (tmp / "once.html")
    once.write_text(FIXTURE, encoding="utf-8")
    inject(once, "podcasts/lead_2026-01-03.ogg")
    html_once = once.read_text()
    # splice the injected blocks twice: what a non-idempotent injector produced
    css = html_once[html_once.index("<style>"):html_once.index("</style>") + len("</style>")]
    pill = html_once[html_once.index('<div class="podcast-pill">'):]
    broken.write_text(html_once.replace(css, css + css, 1), encoding="utf-8")
    check("fixture col doppione", broken.read_text(), (1, 2, 1, 1))
    inject(broken, "podcasts/lead_2026-01-04.ogg")
    check("sanato dall'injector", broken.read_text(), (1, 1, 1, 1), "podcasts/lead_2026-01-04.ogg")
    assert pill  # keep the variable meaningful

    print("\n=== 5. il resto della pagina e' intatto ===")
    out = page.read_text()
    structural = (
        out.rstrip().endswith("</html>"),
        out.count("</head>"), out.count("</body>"), out.count("lead-zone"),
        "wire ticker must survive" in out,
        out.count("<article"), out.count("</article>"),
    )
    good = structural == (True, 1, 1, 1, True, 1, 1)
    print(f"  {'✓' if good else '✗'} </html>|head|body|lead-zone|ticker|article={structural}")
    if not good:
        failures.append("page structure damaged")

    print("\n=== 6. fixture reale, se il render di oggi esiste ===")
    today = pathlib.Path("/tmp/v2/output/index.html")
    if today.exists():
        real = tmp / "real_today.html"
        real.write_text(today.read_text(encoding="utf-8"), encoding="utf-8")
        inject(real, "podcasts/lead_2026-01-05.ogg")
        inject(real, "podcasts/lead_2026-01-05.ogg")
        check("doppia iniezione sulla pagina vera", real.read_text(), (1, 1, 1, 1),
              "podcasts/lead_2026-01-05.ogg")
    else:
        print("  - saltato: /tmp/v2/output/index.html non presente")

    print()
    if failures:
        print(f"✗ FALLITO: {failures}")
        return 1
    print("✓ tutti i test passati: l'injector e' idempotente")
    return 0


if __name__ == "__main__":
    sys.exit(main())
